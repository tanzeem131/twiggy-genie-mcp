"""Streaming SSE chat router driving the Genie agent."""

from __future__ import annotations

import json

from fastapi import APIRouter, Depends, HTTPException
from fastapi.security import HTTPAuthorizationCredentials
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession
from sse_starlette.sse import EventSourceResponse

from app.agent.graph import run_genie_turn
from app.agent.prompts import PROMPT_VERSION
from app.auth.dependencies import bearer_scheme, get_current_user
from app.database import get_db
from app.models.audit import ChatMessage, ChatSession
from app.models.user import User
from app.schemas.commerce import ChatRequest
from app.services import cart as cart_svc
from app.services.context import get_local_context
from app.services.memory import get_user_usual

router = APIRouter(prefix="/api/chat", tags=["chat"])


@router.post("/stream")
async def chat_stream(
    body: ChatRequest,
    credentials: HTTPAuthorizationCredentials | None = Depends(bearer_scheme),
    user: User = Depends(get_current_user),
    db: AsyncSession = Depends(get_db),
):
    if not credentials:
        raise HTTPException(status_code=401, detail="Bearer token required")
    user_token = credentials.credentials

    if body.session_id:
        session = (
            await db.execute(
                select(ChatSession).where(ChatSession.id == body.session_id, ChatSession.user_id == user.id)
            )
        ).scalar_one_or_none()
        if not session:
            raise HTTPException(status_code=404, detail="Chat session not found")
    else:
        session = ChatSession(
            user_id=user.id,
            title=body.message[:60],
            prompt_version=PROMPT_VERSION,
        )
        db.add(session)
        await db.commit()
        await db.refresh(session)

    history_rows = (
        await db.execute(
            select(ChatMessage)
            .where(ChatMessage.session_id == session.id)
            .order_by(ChatMessage.created_at.asc())
        )
    ).scalars().all()
    history: list[dict[str, str]] = []
    recent_start = max(0, len(history_rows) - 8)
    for idx, m in enumerate(history_rows):
        content = m.content
        if m.role == "assistant" and idx >= recent_start and m.tool_calls_json:
            refs_list = [
                tc["refs"]
                for tc in m.tool_calls_json
                if isinstance(tc, dict) and tc.get("refs")
            ]
            if refs_list:
                # Hidden from UI/DB; lets LLM read exact dish/restaurant/confirmation/order IDs next turn
                content = f"{content}\n[tool_refs: {json.dumps(refs_list, ensure_ascii=False)}]"
        history.append({"role": m.role, "content": content})

    db.add(ChatMessage(session_id=session.id, user_id=user.id, role="user", content=body.message))
    await db.commit()

    cart_summary = await cart_svc.view_cart(db, user)
    usual_orders = await get_user_usual(db, user.id, limit=3)
    local_context = await get_local_context(user.city, user.lat, user.lng)

    async def event_gen():
        yield {"event": "session", "data": json.dumps({"session_id": session.id})}
        async for evt in run_genie_turn(
            user=user,
            user_token=user_token,
            history=history,
            user_message=body.message,
            cart_summary=cart_summary,
            usual_orders=usual_orders,
            local_context=local_context,
        ):
            if evt["event"] == "done":
                d = evt["data"]
                db.add(
                    ChatMessage(
                        session_id=session.id,
                        user_id=user.id,
                        role="assistant",
                        content=d["content"],
                        tool_calls_json=d["tool_calls"],
                        latency_ms=d["latency_ms"],
                        input_tokens=d["input_tokens"],
                        output_tokens=d["output_tokens"],
                        cost_usd=d["cost_usd"],
                    )
                )
                await db.commit()
            yield {"event": evt["event"], "data": json.dumps(evt["data"], ensure_ascii=False)}

    return EventSourceResponse(
        event_gen(),
        headers={"Cache-Control": "no-cache", "X-Accel-Buffering": "no"},
    )

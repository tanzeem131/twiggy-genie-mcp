"""Genie ordering agent talking to Twiggy's own /mcp endpoint using real MCP JSON schemas."""

from __future__ import annotations

import json
import time
from typing import Any, AsyncIterator

from langchain_core.messages import AIMessage, BaseMessage, HumanMessage, SystemMessage, ToolMessage

from app.agent.callbacks import RunMetrics
from app.agent.llm_factory import build_chat_llm
from app.agent.mcp_client import call_mcp_tool, list_mcp_tools
from app.agent.prompts import GENIE_SYSTEM_PROMPT
from app.agent.scope_gate import REFUSAL_MESSAGE, check_scope
from app.models.user import User


def _build_llm():
    return build_chat_llm(temperature=0.1, streaming=True)


def _to_openai_tool_schema(td: dict[str, Any]) -> dict[str, Any]:
    """Convert an MCP tool definition into a standard strict OpenAI tool schema."""
    raw_schema = dict(td.get("input_schema") or {})
    raw_schema.setdefault("type", "object")
    raw_schema.setdefault("properties", {})
    raw_schema.pop("$schema", None)
    raw_schema.setdefault("additionalProperties", False)
    return {
        "type": "function",
        "function": {
            "name": td["name"],
            "description": td.get("description") or td["name"],
            "parameters": raw_schema,
        },
    }


def _extract_text_content(content: Any) -> str:
    if content is None:
        return ""
    if isinstance(content, str):
        return content
    if isinstance(content, list):
        parts: list[str] = []
        for block in content:
            if isinstance(block, str):
                parts.append(block)
            elif isinstance(block, dict) and block.get("text"):
                parts.append(str(block["text"]))
        return "\n".join(parts)
    return str(content)


async def run_genie_turn(
    *,
    user: User,
    user_token: str,
    history: list[dict[str, str]],
    user_message: str,
    cart_summary: dict[str, Any],
    usual_orders: list[dict[str, Any]] | None = None,
    local_context: str = "",
    max_steps: int = 10,
) -> AsyncIterator[dict[str, Any]]:
    """Stream structured events: tool_start, tool_end, token, done."""
    t_start = time.perf_counter()
    metrics = RunMetrics()

    # Two-tier scope gate runs BEFORE touching /mcp or sending 9 tool schemas
    scope = await check_scope(
        user_message,
        has_active_cart=bool(cart_summary.get("item_count")),
        has_history=bool(history),
    )
    metrics.input_tokens += scope.input_tokens
    metrics.output_tokens += scope.output_tokens
    if not scope.in_scope:
        metrics.latency_ms = int((time.perf_counter() - t_start) * 1000)
        yield {"event": "token", "data": {"text": REFUSAL_MESSAGE, "replace": True}}
        yield {
            "event": "done",
            "data": {
                "content": REFUSAL_MESSAGE,
                "tool_calls": [],
                "scope_tier": scope.tier,
                "latency_ms": metrics.latency_ms,
                "input_tokens": metrics.input_tokens,
                "output_tokens": metrics.output_tokens,
                "cost_usd": metrics.cost_usd,
            },
        }
        return

    # Discover tools dynamically from /mcp using the user's Bearer JWT
    mcp_tool_defs = await list_mcp_tools(user_token)
    tool_schemas = [_to_openai_tool_schema(td) for td in mcp_tool_defs]
    llm = _build_llm().bind_tools(tool_schemas)

    usual_summary = (
        json.dumps(usual_orders, ensure_ascii=False)
        if usual_orders
        else "none yet"
    )
    system_text = GENIE_SYSTEM_PROMPT.format(
        full_name=user.full_name or user.email,
        city=user.city,
        address=user.address,
        diet=user.diet,
        allergens=", ".join(user.allergens) if user.allergens else "none",
        default_budget=user.default_budget,
        cart_summary=json.dumps(cart_summary, ensure_ascii=False),
        usual_summary=usual_summary,
        local_context=local_context or "unavailable",
    )

    messages: list[BaseMessage] = [SystemMessage(content=system_text)]
    for h in history[-12:]:
        if h["role"] == "user":
            messages.append(HumanMessage(content=h["content"]))
        elif h["role"] == "assistant":
            messages.append(AIMessage(content=h["content"]))
    messages.append(HumanMessage(content=user_message))

    final_text = ""
    for _ in range(max_steps):
        full_msg = None
        step_text_parts: list[str] = []

        async for chunk in llm.astream(messages):
            full_msg = chunk if full_msg is None else (full_msg + chunk)
            delta = _extract_text_content(getattr(chunk, "content", None))
            if delta:
                step_text_parts.append(delta)
                yield {"event": "token", "data": {"text": delta}}

        if full_msg is None:
            continue

        metrics.add_usage(getattr(full_msg, "usage_metadata", None))
        messages.append(full_msg)

        tool_calls = getattr(full_msg, "tool_calls", None) or []
        if not tool_calls:
            final_text = "".join(step_text_parts) or _extract_text_content(full_msg.content)
            if not step_text_parts and final_text:
                yield {"event": "token", "data": {"text": final_text, "replace": True}}
            break

        # If the model streamed brief filler text before invoking a tool, clear it cleanly
        if step_text_parts:
            yield {"event": "token", "data": {"text": "", "replace": True}}

        for tc in tool_calls:
            t_name = tc["name"]
            t_args = dict(tc.get("args") or {})
            t_id = tc.get("id") or t_name
            yield {"event": "tool_start", "data": {"name": t_name, "args": t_args}}

            tc_t0 = time.perf_counter()
            result = await call_mcp_tool(user_token, t_name, t_args)
            tc_ms = int((time.perf_counter() - tc_t0) * 1000)

            entry = metrics.record_tool(t_name, t_args, result, tc_ms)
            yield {"event": "tool_end", "data": {**entry, "result": result}}

            messages.append(
                ToolMessage(
                    content=json.dumps(result, ensure_ascii=False),
                    tool_call_id=t_id,
                    name=t_name,
                )
            )
    else:
        final_text = "I hit the maximum tool-call limit for this turn. Please try rephrasing your request."
        yield {"event": "token", "data": {"text": final_text, "replace": True}}

    metrics.latency_ms = int((time.perf_counter() - t_start) * 1000)
    yield {
        "event": "done",
        "data": {
            "content": final_text,
            "tool_calls": metrics.tool_calls,
            "latency_ms": metrics.latency_ms,
            "input_tokens": metrics.input_tokens,
            "output_tokens": metrics.output_tokens,
            "cost_usd": metrics.cost_usd,
        },
    }

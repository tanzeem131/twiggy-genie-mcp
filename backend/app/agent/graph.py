"""Genie ordering agent talking to Twiggy's own /mcp endpoint using real MCP JSON schemas."""

from __future__ import annotations

import json
import time
from typing import Any, AsyncIterator

from langchain_core.messages import AIMessage, BaseMessage, HumanMessage, SystemMessage, ToolMessage

from app.agent.callbacks import RunMetrics
from app.agent.mcp_client import call_mcp_tool, list_mcp_tools
from app.agent.prompts import GENIE_SYSTEM_PROMPT
from app.agent.scope_gate import REFUSAL_MESSAGE, check_scope
from app.config import settings
from app.models.user import User


def _build_llm():
    provider = settings.llm_provider.strip().lower()
    if provider == "gemini":
        from langchain_google_genai import ChatGoogleGenerativeAI

        return ChatGoogleGenerativeAI(
            model=settings.llm_model,
            google_api_key=settings.llm_api_key,
            temperature=0.1,
        )
    # Groq, OpenRouter, and OpenAI all speak the OpenAI-compatible Chat Completions API
    from langchain_openai import ChatOpenAI

    base_url = settings.llm_base_url or (
        "https://api.groq.com/openai/v1"
        if provider == "groq"
        else "https://openrouter.ai/api/v1"
        if provider == "openrouter"
        else None
    )
    return ChatOpenAI(
        model=settings.llm_model,
        api_key=settings.llm_api_key,
        base_url=base_url,
        temperature=0.1,
    )


def _to_openai_tool_schema(td: dict[str, Any]) -> dict[str, Any]:
    """Convert an MCP tool definition into a standard typed tool schema (no kwargs wrapper)."""
    raw_schema = dict(td.get("input_schema") or {})
    raw_schema.setdefault("type", "object")
    raw_schema.setdefault("properties", {})
    # Strip JSON Schema draft keys that Gemini's function-calling schema parser ignores/rejects
    raw_schema.pop("$schema", None)
    raw_schema.pop("additionalProperties", None)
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
        yield {"event": "token", "data": {"text": REFUSAL_MESSAGE}}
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

    system_text = GENIE_SYSTEM_PROMPT.format(
        full_name=user.full_name or user.email,
        city=user.city,
        address=user.address,
        diet=user.diet,
        allergens=", ".join(user.allergens) if user.allergens else "none",
        default_budget=user.default_budget,
        cart_summary=json.dumps(cart_summary, ensure_ascii=False),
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
        ai_msg = await llm.ainvoke(messages)
        metrics.add_usage(getattr(ai_msg, "usage_metadata", None))
        messages.append(ai_msg)

        if not getattr(ai_msg, "tool_calls", None):
            final_text = _extract_text_content(ai_msg.content)
            yield {"event": "token", "data": {"text": final_text}}
            break

        for tc in ai_msg.tool_calls:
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
        yield {"event": "token", "data": {"text": final_text}}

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

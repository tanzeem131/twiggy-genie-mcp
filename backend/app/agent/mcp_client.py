"""Streamable HTTP MCP client that forwards the authenticated user's Bearer JWT."""

from __future__ import annotations

import json
from typing import Any

import httpx2
from mcp import ClientSession
from mcp.client.streamable_http import streamable_http_client

from app.config import settings


def _make_http_client(user_token: str) -> httpx2.AsyncClient:
    return httpx2.AsyncClient(
        headers={"Authorization": f"Bearer {user_token}"},
        timeout=30.0,
    )


async def list_mcp_tools(user_token: str) -> list[dict[str, Any]]:
    async with _make_http_client(user_token) as http_client:
        async with streamable_http_client(settings.mcp_base_url, http_client=http_client) as (read, write):
            async with ClientSession(read, write) as session:
                await session.initialize()
                tools_res = await session.list_tools()
                return [
                    {
                        "name": t.name,
                        "description": t.description or "",
                        "input_schema": getattr(t, "input_schema", None) or getattr(t, "inputSchema", {}),
                    }
                    for t in tools_res.tools
                ]


async def call_mcp_tool(user_token: str, tool_name: str, arguments: dict[str, Any]) -> dict[str, Any]:
    async with _make_http_client(user_token) as http_client:
        async with streamable_http_client(settings.mcp_base_url, http_client=http_client) as (read, write):
            async with ClientSession(read, write) as session:
                await session.initialize()
                result = await session.call_tool(tool_name, arguments)
                is_err = bool(getattr(result, "is_error", False) or getattr(result, "isError", False))
                structured = getattr(result, "structured_content", None)
                if structured is None:
                    structured = getattr(result, "structuredContent", None)
                if structured is not None and not is_err:
                    return structured
                for block in getattr(result, "content", []) or []:
                    text = getattr(block, "text", None)
                    if text:
                        try:
                            parsed = json.loads(text)
                            if is_err and isinstance(parsed, dict):
                                parsed.setdefault("ok", False)
                            return parsed
                        except json.JSONDecodeError:
                            if is_err:
                                return {"ok": False, "error_code": "MCP_TOOL_ERROR", "message": text}
                            return {"ok": True, "text": text}
                return {"ok": not is_err}

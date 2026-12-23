"""Tool-call trace collector and token/cost estimator."""

from __future__ import annotations

from dataclasses import dataclass, field
from typing import Any

from app.config import settings


@dataclass
class RunMetrics:
    tool_calls: list[dict[str, Any]] = field(default_factory=list)
    input_tokens: int = 0
    output_tokens: int = 0
    latency_ms: int = 0

    def record_tool(self, name: str, args: dict[str, Any], result: dict[str, Any], latency_ms: int) -> dict[str, Any]:
        entry = {
            "name": name,
            "args": args,
            "ok": bool(result.get("ok", True)) if isinstance(result, dict) else True,
            "error_code": result.get("error_code") if isinstance(result, dict) else None,
            "latency_ms": latency_ms,
        }
        self.tool_calls.append(entry)
        return entry

    def add_usage(self, usage_meta: dict[str, Any] | None) -> None:
        if not usage_meta:
            return
        self.input_tokens += int(usage_meta.get("input_tokens") or 0)
        self.output_tokens += int(usage_meta.get("output_tokens") or 0)

    @property
    def cost_usd(self) -> float:
        in_cost = (self.input_tokens / 1_000_000) * settings.input_token_cost_per_1m
        out_cost = (self.output_tokens / 1_000_000) * settings.output_token_cost_per_1m
        return round(in_cost + out_cost, 6)

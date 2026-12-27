"""Tool-call trace collector and token/cost estimator."""

from __future__ import annotations

from dataclasses import dataclass, field
from typing import Any

from app.config import settings


def _extract_compact_refs(name: str, result: dict[str, Any]) -> dict[str, Any] | None:
    """Capture minimal IDs from tool outputs so follow-up turns never guess dish/order/confirmation IDs."""
    if not isinstance(result, dict) or not result.get("ok", True):
        return None
    if name in ("search_dishes", "get_menu"):
        dishes = result.get("dishes") or []
        if dishes:
            return {
                "dishes": [
                    {
                        "id": d.get("id"),
                        "name": d.get("name"),
                        "price": d.get("price"),
                        "restaurant_id": d.get("restaurant_id"),
                    }
                    for d in dishes[:15]
                    if d.get("id")
                ]
            }
    elif name == "search_restaurants":
        rests = result.get("restaurants") or []
        if rests:
            return {
                "restaurants": [
                    {"id": r.get("id"), "name": r.get("name"), "is_open": r.get("is_open")}
                    for r in rests[:10]
                    if r.get("id")
                ]
            }
    elif name == "preview_order" and result.get("confirmation_id"):
        return {
            "confirmation_id": result.get("confirmation_id"),
            "restaurant_id": result.get("restaurant_id"),
            "total_inr": result.get("total_inr"),
            "requires_high_value_confirm": bool(result.get("requires_high_value_confirm")),
        }
    elif name in ("place_order", "track_order") and result.get("order_id"):
        return {"order_id": result.get("order_id"), "status": result.get("status")}
    elif name in ("add_to_cart", "update_cart_item", "view_cart"):
        items = result.get("items") or []
        if items:
            return {
                "cart_items": [
                    {"id": i.get("dish_id"), "name": i.get("name"), "qty": i.get("quantity")}
                    for i in items[:15]
                    if i.get("dish_id")
                ]
            }
    return None


@dataclass
class RunMetrics:
    tool_calls: list[dict[str, Any]] = field(default_factory=list)
    input_tokens: int = 0
    output_tokens: int = 0
    latency_ms: int = 0

    def record_tool(self, name: str, args: dict[str, Any], result: dict[str, Any], latency_ms: int) -> dict[str, Any]:
        entry: dict[str, Any] = {
            "name": name,
            "args": args,
            "ok": bool(result.get("ok", True)) if isinstance(result, dict) else True,
            "error_code": result.get("error_code") if isinstance(result, dict) else None,
            "latency_ms": latency_ms,
        }
        refs = _extract_compact_refs(name, result)
        if refs:
            entry["refs"] = refs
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

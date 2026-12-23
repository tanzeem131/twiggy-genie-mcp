"""Budget and high-value order (> ₹2,000) guardrail helpers."""

from __future__ import annotations

from typing import Optional

from app.config import settings


def compute_order_totals(subtotal_inr: int) -> dict[str, int]:
    subtotal = max(0, int(subtotal_inr))
    delivery_fee = 0 if subtotal == 0 or subtotal >= 499 else 35
    tax = round(subtotal * 0.05)
    total = subtotal + delivery_fee + tax
    return {
        "subtotal_inr": subtotal,
        "delivery_fee_inr": delivery_fee,
        "tax_inr": tax,
        "total_inr": total,
    }


def evaluate_budget_rules(total_inr: int, default_budget: int) -> dict[str, object]:
    requires_high_value = total_inr > settings.high_value_threshold_inr
    exceeds_default = total_inr > default_budget
    warning: Optional[str] = None

    if requires_high_value:
        warning = (
            f"Order total ₹{total_inr} exceeds ₹{settings.high_value_threshold_inr}. "
            "A second explicit confirmation is required before placing this order."
        )
    elif exceeds_default:
        warning = f"Order total ₹{total_inr} is above your default budget of ₹{default_budget}."

    return {
        "requires_high_value_confirm": requires_high_value,
        "exceeds_default_budget": exceeds_default,
        "budget_warning": warning,
    }

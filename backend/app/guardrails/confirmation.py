"""Confirmation ID generation and cart-hash binding."""

from __future__ import annotations

import hashlib
import json
import secrets
from typing import Iterable


def generate_confirmation_id() -> str:
    return f"conf_{secrets.token_urlsafe(24)}"


def compute_cart_hash(
    *,
    user_id: str,
    restaurant_id: str,
    items: Iterable[dict],
    delivery_address: str,
) -> str:
    normalized_items = sorted(
        (
            {
                "dish_id": str(i["dish_id"]),
                "quantity": int(i["quantity"]),
                "unit_price": int(i["unit_price"]),
            }
            for i in items
        ),
        key=lambda x: x["dish_id"],
    )
    payload = {
        "user_id": str(user_id),
        "restaurant_id": str(restaurant_id),
        "items": normalized_items,
        "delivery_address": delivery_address.strip(),
    }
    raw = json.dumps(payload, sort_keys=True, separators=(",", ":")).encode("utf-8")
    return hashlib.sha256(raw).hexdigest()

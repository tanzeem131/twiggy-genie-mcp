"""Preference memory service built from past completed orders ("your usual?")."""

from __future__ import annotations

from typing import Any

from sqlalchemy import desc, func, select
from sqlalchemy.ext.asyncio import AsyncSession

from app.models.catalog import Restaurant
from app.models.order import Order, OrderItem


async def get_user_usual(db: AsyncSession, user_id: str, limit: int = 3) -> list[dict[str, Any]]:
    stmt = (
        select(
            Order.restaurant_id,
            Restaurant.name.label("restaurant_name"),
            OrderItem.dish_id,
            OrderItem.dish_name,
            func.count(OrderItem.id).label("order_count"),
        )
        .join(OrderItem, OrderItem.order_id == Order.id)
        .join(Restaurant, Restaurant.id == Order.restaurant_id)
        .where(Order.user_id == user_id, Order.status != "CANCELLED")
        .group_by(Order.restaurant_id, Restaurant.name, OrderItem.dish_id, OrderItem.dish_name)
        .order_by(desc("order_count"))
        .limit(limit)
    )
    rows = (await db.execute(stmt)).all()
    return [
        {
            "restaurant_id": r.restaurant_id,
            "restaurant_name": r.restaurant_name,
            "dish_id": r.dish_id,
            "dish_name": r.dish_name,
            "times_ordered": int(r.order_count),
        }
        for r in rows
    ]

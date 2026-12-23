"""Async order lifecycle simulator with SSE subscriber broadcast."""

from __future__ import annotations

import asyncio
import logging
from typing import Any

from sqlalchemy import select

from app.config import settings
from app.database import AsyncSessionLocal
from app.models.order import Order, OrderEvent

logger = logging.getLogger("twiggy.simulator")

LIFECYCLE = ["PLACED", "ACCEPTED", "PREPARING", "OUT_FOR_DELIVERY", "DELIVERED"]
_SUBSCRIBERS: dict[str, list[asyncio.Queue[dict[str, Any]]]] = {}
_ACTIVE_TASKS: dict[str, asyncio.Task] = {}


def subscribe(order_id: str) -> asyncio.Queue[dict[str, Any]]:
    q: asyncio.Queue[dict[str, Any]] = asyncio.Queue()
    _SUBSCRIBERS.setdefault(order_id, []).append(q)
    return q


def unsubscribe(order_id: str, q: asyncio.Queue[dict[str, Any]]) -> None:
    queues = _SUBSCRIBERS.get(order_id, [])
    if q in queues:
        queues.remove(q)


def _broadcast(order_id: str, event: dict[str, Any]) -> None:
    for q in list(_SUBSCRIBERS.get(order_id, [])):
        q.put_nowait(event)


async def _simulate_order(order_id: str) -> None:
    step_s = max(1, settings.order_sim_step_seconds)
    try:
        for _ in range(len(LIFECYCLE) - 1):
            await asyncio.sleep(step_s)
            async with AsyncSessionLocal() as db:
                order = await db.get(Order, order_id)
                if not order or order.status in ("CANCELLED", "DELIVERED"):
                    break
                idx = LIFECYCLE.index(order.status)
                if idx >= len(LIFECYCLE) - 1:
                    break
                prev = order.status
                nxt = LIFECYCLE[idx + 1]
                order.status = nxt
                note = f"Auto-transitioned to {nxt}."
                db.add(OrderEvent(order_id=order_id, from_status=prev, to_status=nxt, note=note))
                await db.commit()
                _broadcast(order_id, {"order_id": order_id, "from_status": prev, "to_status": nxt, "note": note})
    except asyncio.CancelledError:
        pass
    except Exception:
        logger.exception("Order simulator failed for %s", order_id)
    finally:
        _ACTIVE_TASKS.pop(order_id, None)


def schedule_order_simulation(order_id: str) -> None:
    if order_id in _ACTIVE_TASKS:
        return
    try:
        loop = asyncio.get_running_loop()
        _ACTIVE_TASKS[order_id] = loop.create_task(_simulate_order(order_id))
    except RuntimeError:
        logger.warning("No running event loop to schedule simulator for %s", order_id)


async def rehydrate_active_orders() -> None:
    """Resume simulation for any non-terminal orders on startup."""
    async with AsyncSessionLocal() as db:
        rows = (
            await db.execute(
                select(Order.id).where(Order.status.in_(LIFECYCLE[:-1]))
            )
        ).scalars().all()
    for oid in rows:
        schedule_order_simulation(oid)


async def shutdown_simulator() -> None:
    tasks = list(_ACTIVE_TASKS.values())
    for t in tasks:
        t.cancel()
    if tasks:
        await asyncio.gather(*tasks, return_exceptions=True)
    _ACTIVE_TASKS.clear()

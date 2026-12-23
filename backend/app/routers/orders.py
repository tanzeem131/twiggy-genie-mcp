"""Order preview, placement, tracking, cancellation, and live SSE status stream."""

from __future__ import annotations

import asyncio
import json

from fastapi import APIRouter, Depends, HTTPException
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession
from sse_starlette.sse import EventSourceResponse

from app.auth.dependencies import get_current_user
from app.database import get_db
from app.models.order import Order
from app.models.user import User
from app.schemas.commerce import CancelOrderRequest, PlaceOrderRequest, PreviewOrderRequest
from app.services import orders as order_svc
from app.services.simulator import schedule_order_simulation, subscribe, unsubscribe

router = APIRouter(prefix="/api/orders", tags=["orders"])


@router.post("/preview")
async def preview(
    body: PreviewOrderRequest,
    user: User = Depends(get_current_user),
    db: AsyncSession = Depends(get_db),
):
    res = await order_svc.preview_order(db, user, delivery_address=body.delivery_address)
    if not res.get("ok"):
        raise HTTPException(status_code=400, detail=res)
    return res


@router.post("")
async def place(
    body: PlaceOrderRequest,
    user: User = Depends(get_current_user),
    db: AsyncSession = Depends(get_db),
):
    res = await order_svc.place_order(
        db,
        user,
        confirmation_id=body.confirmation_id,
        confirm_high_value=body.confirm_high_value,
        on_order_placed=schedule_order_simulation,
    )
    if not res.get("ok"):
        raise HTTPException(status_code=400, detail=res)
    return res


@router.get("")
async def list_orders(user: User = Depends(get_current_user), db: AsyncSession = Depends(get_db)):
    rows = (
        await db.execute(
            select(Order).where(Order.user_id == user.id).order_by(Order.placed_at.desc()).limit(25)
        )
    ).scalars().all()
    return {
        "orders": [
            {
                "order_id": o.id,
                "restaurant_id": o.restaurant_id,
                "status": o.status,
                "total_inr": o.total_inr,
                "eta_minutes": o.eta_minutes,
                "placed_at": o.placed_at.isoformat(),
            }
            for o in rows
        ]
    }


@router.get("/{order_id}")
async def get_order(
    order_id: str,
    user: User = Depends(get_current_user),
    db: AsyncSession = Depends(get_db),
):
    res = await order_svc.track_order(db, user, order_id=order_id)
    if not res.get("ok"):
        raise HTTPException(status_code=404, detail=res)
    return res


@router.post("/{order_id}/cancel")
async def cancel(
    order_id: str,
    body: CancelOrderRequest,
    user: User = Depends(get_current_user),
    db: AsyncSession = Depends(get_db),
):
    res = await order_svc.cancel_order(db, user, order_id=order_id, reason=body.reason)
    if not res.get("ok"):
        raise HTTPException(status_code=400, detail=res)
    return res


@router.get("/{order_id}/stream")
async def stream_order_status(
    order_id: str,
    user: User = Depends(get_current_user),
    db: AsyncSession = Depends(get_db),
):
    initial = await order_svc.track_order(db, user, order_id=order_id)
    if not initial.get("ok"):
        raise HTTPException(status_code=404, detail=initial)

    oid = initial["order_id"]

    async def event_gen():
        q = subscribe(oid)
        try:
            yield {"event": "status", "data": json.dumps(initial)}
            if initial["status"] in ("DELIVERED", "CANCELLED"):
                return
            while True:
                try:
                    evt = await asyncio.wait_for(q.get(), timeout=30.0)
                    yield {"event": "status", "data": json.dumps(evt)}
                    if evt.get("to_status") in ("DELIVERED", "CANCELLED"):
                        return
                except asyncio.TimeoutError:
                    yield {"event": "ping", "data": "{}"}
        finally:
            unsubscribe(oid, q)

    return EventSourceResponse(event_gen())

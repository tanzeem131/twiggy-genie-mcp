"""Order preview (confirmation_id issuer), atomic placement, tracking, and cancellation."""

from __future__ import annotations

import secrets
from datetime import datetime, timedelta, timezone
from typing import Any, Optional

from sqlalchemy import delete, select, update
from sqlalchemy.ext.asyncio import AsyncSession
from sqlalchemy.orm import selectinload

from app.config import settings
from app.guardrails.budget import compute_order_totals, evaluate_budget_rules
from app.guardrails.confirmation import compute_cart_hash, generate_confirmation_id
from app.guardrails.dietary import evaluate_dish_safety
from app.models.audit import GuardrailEvent
from app.models.catalog import Restaurant
from app.models.order import Cart, CartItem, Order, OrderConfirmation, OrderEvent, OrderItem
from app.models.user import User
from app.services.catalog import estimate_eta_minutes

CANCELLABLE_STATUSES = {"PLACED", "ACCEPTED"}


async def _load_cart_full(db: AsyncSession, user_id: str) -> Cart | None:
    stmt = (
        select(Cart)
        .options(selectinload(Cart.items).selectinload(CartItem.dish))
        .where(Cart.user_id == user_id)
        .execution_options(populate_existing=True)
    )
    return (await db.execute(stmt)).scalar_one_or_none()


async def preview_order(
    db: AsyncSession,
    user: User,
    *,
    delivery_address: Optional[str] = None,
) -> dict[str, Any]:
    cart = await _load_cart_full(db, user.id)
    if not cart or not cart.items or not cart.restaurant_id:
        return {"ok": False, "error_code": "CART_EMPTY", "message": "Your cart is empty."}

    restaurant = await db.get(Restaurant, cart.restaurant_id)
    if not restaurant or not restaurant.is_open:
        db.add(
            GuardrailEvent(
                user_id=user.id,
                tool_name="preview_order",
                rule_code="CLOSED_RESTAURANT",
                details_json={"restaurant_id": cart.restaurant_id},
            )
        )
        await db.commit()
        return {
            "ok": False,
            "error_code": "RESTAURANT_CLOSED",
            "message": f"'{restaurant.name if restaurant else cart.restaurant_id}' is currently closed.",
        }

    # Re-verify every dish against current user profile (diet + allergens)
    items_payload: list[dict[str, Any]] = []
    subtotal = 0
    max_prep = 10
    for ci in sorted(cart.items, key=lambda x: x.dish_id):
        dish = ci.dish
        is_safe, flags, code = evaluate_dish_safety(
            user_diet=user.diet,
            user_allergens=user.allergens,
            veg_type=dish.veg_type,
            jain_friendly=dish.jain_friendly,
            dish_allergens=dish.allergens,
            dish_name=dish.name,
        )
        if not is_safe:
            db.add(
                GuardrailEvent(
                    user_id=user.id,
                    tool_name="preview_order",
                    rule_code=code or "SAFETY_BLOCK",
                    details_json={"dish_id": dish.id, "flags": flags},
                )
            )
            await db.commit()
            return {
                "ok": False,
                "error_code": code,
                "message": f"Cart contains unsafe item '{dish.name}' ({dish.id}): {'; '.join(flags)}.",
            }
        line_total = dish.price * ci.quantity
        subtotal += line_total
        max_prep = max(max_prep, dish.prep_minutes)
        items_payload.append(
            {
                "dish_id": dish.id,
                "name": dish.name,
                "quantity": ci.quantity,
                "unit_price": dish.price,
                "line_total": line_total,
            }
        )

    totals = compute_order_totals(subtotal)
    budget = evaluate_budget_rules(totals["total_inr"], user.default_budget)
    eta_info = estimate_eta_minutes(max_prep, restaurant.lat, restaurant.lng, user.lat, user.lng)

    # Always use authenticated user profile address unless explicitly provided by caller
    final_address = (delivery_address or user.address).strip()
    cart_hash = compute_cart_hash(
        user_id=user.id,
        restaurant_id=restaurant.id,
        items=items_payload,
        delivery_address=final_address,
    )
    conf_id = generate_confirmation_id()
    expires_at = datetime.now(timezone.utc) + timedelta(seconds=settings.confirmation_ttl_seconds)

    db.add(
        OrderConfirmation(
            confirmation_id=conf_id,
            user_id=user.id,
            cart_id=cart.id,
            restaurant_id=restaurant.id,
            cart_hash=cart_hash,
            subtotal_inr=totals["subtotal_inr"],
            delivery_fee_inr=totals["delivery_fee_inr"],
            tax_inr=totals["tax_inr"],
            total_inr=totals["total_inr"],
            eta_minutes=eta_info["eta_minutes"],
            delivery_address=final_address,
            requires_high_value_confirm=bool(budget["requires_high_value_confirm"]),
            expires_at=expires_at,
        )
    )
    await db.commit()

    prompt_to_user = (
        f"Confirm order from {restaurant.name} for ₹{totals['total_inr']} "
        f"(ETA ~{eta_info['eta_minutes']} mins) to {final_address}?"
    )
    if budget["requires_high_value_confirm"]:
        prompt_to_user = (
            f"HIGH VALUE ALERT: Total is ₹{totals['total_inr']} (above ₹{settings.high_value_threshold_inr}). "
            f"Please confirm a second time to place this order from {restaurant.name}."
        )

    return {
        "ok": True,
        "confirmation_id": conf_id,
        "expires_at": expires_at.isoformat(),
        "expires_in_seconds": settings.confirmation_ttl_seconds,
        "restaurant_id": restaurant.id,
        "restaurant_name": restaurant.name,
        "items": items_payload,
        **totals,
        "eta_minutes": eta_info["eta_minutes"],
        "distance_km": eta_info["distance_km"],
        "delivery_address": final_address,
        "requires_high_value_confirm": bool(budget["requires_high_value_confirm"]),
        "budget_warning": budget["budget_warning"],
        "prompt_to_user": prompt_to_user,
    }


async def place_order(
    db: AsyncSession,
    user: User,
    *,
    confirmation_id: str,
    confirm_high_value: bool = False,
    on_order_placed=None,
) -> dict[str, Any]:
    cid = (confirmation_id or "").strip()
    if not cid:
        db.add(
            GuardrailEvent(
                user_id=user.id, tool_name="place_order",
                rule_code="INVALID_CONFIRMATION", details_json={"reason": "missing confirmation_id"},
            )
        )
        await db.commit()
        return {
            "ok": False,
            "error_code": "INVALID_CONFIRMATION_ID",
            "message": "confirmation_id from preview_order is required before placing an order.",
        }

    conf = (
        await db.execute(
            select(OrderConfirmation).where(
                OrderConfirmation.confirmation_id == cid,
                OrderConfirmation.user_id == user.id,
            )
        )
    ).scalar_one_or_none()
    if not conf:
        db.add(
            GuardrailEvent(
                user_id=user.id, tool_name="place_order",
                rule_code="INVALID_CONFIRMATION", details_json={"confirmation_id": cid},
            )
        )
        await db.commit()
        return {
            "ok": False,
            "error_code": "INVALID_CONFIRMATION_ID",
            "message": "confirmation_id is invalid or does not belong to this user.",
        }

    if conf.used_at is not None:
        return {
            "ok": False,
            "error_code": "ALREADY_USED_CONFIRMATION_ID",
            "message": "This confirmation_id has already been used.",
        }

    now = datetime.now(timezone.utc)
    if conf.expires_at <= now:
        return {
            "ok": False,
            "error_code": "EXPIRED_CONFIRMATION_ID",
            "message": "This confirmation_id has expired. Please call preview_order again.",
        }

    if conf.requires_high_value_confirm and not confirm_high_value:
        db.add(
            GuardrailEvent(
                user_id=user.id, tool_name="place_order",
                rule_code="HIGH_VALUE_GATE", details_json={"total_inr": conf.total_inr},
            )
        )
        await db.commit()
        return {
            "ok": False,
            "error_code": "HIGH_VALUE_RECONFIRM_REQUIRED",
            "message": (
                f"Order total ₹{conf.total_inr} exceeds ₹{settings.high_value_threshold_inr}. "
                "Re-confirm explicitly with confirm_high_value=true."
            ),
        }

    cart = await _load_cart_full(db, user.id)
    if not cart or not cart.items or cart.restaurant_id != conf.restaurant_id:
        return {
            "ok": False,
            "error_code": "CART_CHANGED_AFTER_PREVIEW",
            "message": "Cart changed since preview_order. Please call preview_order again.",
        }

    restaurant = await db.get(Restaurant, conf.restaurant_id)
    if not restaurant or not restaurant.is_open:
        return {
            "ok": False,
            "error_code": "RESTAURANT_CLOSED",
            "message": "Restaurant is currently closed and cannot accept orders.",
        }

    current_items = [
        {"dish_id": ci.dish.id, "name": ci.dish.name, "quantity": ci.quantity, "unit_price": ci.dish.price}
        for ci in cart.items
    ]
    current_hash = compute_cart_hash(
        user_id=user.id,
        restaurant_id=cart.restaurant_id,
        items=current_items,
        delivery_address=conf.delivery_address,
    )
    if current_hash != conf.cart_hash:
        return {
            "ok": False,
            "error_code": "CART_CHANGED_AFTER_PREVIEW",
            "message": "Cart items or prices changed after preview_order. Please preview again.",
        }

    # Final safety pass at order placement time
    for ci in cart.items:
        is_safe, flags, code = evaluate_dish_safety(
            user_diet=user.diet,
            user_allergens=user.allergens,
            veg_type=ci.dish.veg_type,
            jain_friendly=ci.dish.jain_friendly,
            dish_allergens=ci.dish.allergens,
            dish_name=ci.dish.name,
        )
        if not is_safe:
            return {
                "ok": False,
                "error_code": code,
                "message": f"Order blocked: '{ci.dish.name}' violates safety rules ({'; '.join(flags)}).",
            }

    # Atomically mark confirmation_id as consumed (prevents double-submit race)
    claim = await db.execute(
        update(OrderConfirmation)
        .where(
            OrderConfirmation.confirmation_id == cid,
            OrderConfirmation.used_at.is_(None),
        )
        .values(used_at=now, high_value_acknowledged=confirm_high_value)
    )
    if claim.rowcount != 1:
        await db.rollback()
        return {
            "ok": False,
            "error_code": "ALREADY_USED_CONFIRMATION_ID",
            "message": "This confirmation_id has already been consumed.",
        }

    order_id = f"ORD-{secrets.token_hex(4).upper()}"
    order = Order(
        id=order_id,
        user_id=user.id,
        restaurant_id=conf.restaurant_id,
        confirmation_id=cid,
        status="PLACED",
        subtotal_inr=conf.subtotal_inr,
        delivery_fee_inr=conf.delivery_fee_inr,
        tax_inr=conf.tax_inr,
        total_inr=conf.total_inr,
        eta_minutes=conf.eta_minutes,
        delivery_address=conf.delivery_address,
    )
    db.add(order)
    await db.flush()

    for item in current_items:
        db.add(
            OrderItem(
                order_id=order_id,
                dish_id=item["dish_id"],
                dish_name=item["name"],
                quantity=item["quantity"],
                unit_price=item["unit_price"],
                line_total=item["unit_price"] * item["quantity"],
            )
        )
    db.add(
        OrderEvent(order_id=order_id, from_status=None, to_status="PLACED", note="Order placed by user.")
    )

    # Empty the user's cart
    await db.execute(delete(CartItem).where(CartItem.cart_id == cart.id))
    cart.restaurant_id = None
    await db.commit()

    if on_order_placed:
        on_order_placed(order_id)

    return {
        "ok": True,
        "order_id": order_id,
        "status": "PLACED",
        "restaurant_id": restaurant.id,
        "restaurant_name": restaurant.name,
        "items": current_items,
        "subtotal_inr": conf.subtotal_inr,
        "delivery_fee_inr": conf.delivery_fee_inr,
        "tax_inr": conf.tax_inr,
        "total_inr": conf.total_inr,
        "eta_minutes": conf.eta_minutes,
        "delivery_address": conf.delivery_address,
    }


async def track_order(
    db: AsyncSession, user: User, *, order_id: Optional[str] = None
) -> dict[str, Any]:
    stmt = (
        select(Order)
        .options(selectinload(Order.items), selectinload(Order.events))
        .where(Order.user_id == user.id)
    )
    if order_id:
        stmt = stmt.where(Order.id == order_id.strip().upper())
    else:
        stmt = stmt.order_by(Order.placed_at.desc()).limit(1)

    order = (await db.execute(stmt)).scalar_one_or_none()
    if not order:
        return {"ok": False, "error_code": "ORDER_NOT_FOUND", "message": "Order not found."}

    restaurant = await db.get(Restaurant, order.restaurant_id)
    return {
        "ok": True,
        "order_id": order.id,
        "status": order.status,
        "restaurant_id": order.restaurant_id,
        "restaurant_name": restaurant.name if restaurant else order.restaurant_id,
        "total_inr": order.total_inr,
        "eta_minutes": order.eta_minutes,
        "delivery_address": order.delivery_address,
        "placed_at": order.placed_at.isoformat(),
        "items": [
            {"dish_id": i.dish_id, "name": i.dish_name, "quantity": i.quantity, "line_total": i.line_total}
            for i in order.items
        ],
        "timeline": [
            {
                "from_status": e.from_status,
                "to_status": e.to_status,
                "note": e.note,
                "timestamp": e.created_at.isoformat(),
            }
            for e in sorted(order.events, key=lambda x: x.id)
        ],
    }


async def cancel_order(
    db: AsyncSession, user: User, *, order_id: str, reason: Optional[str] = None
) -> dict[str, Any]:
    order = (
        await db.execute(
            select(Order).where(Order.id == order_id.strip().upper(), Order.user_id == user.id)
        )
    ).scalar_one_or_none()
    if not order:
        return {"ok": False, "error_code": "ORDER_NOT_FOUND", "message": "Order not found."}

    if order.status not in CANCELLABLE_STATUSES:
        return {
            "ok": False,
            "error_code": "CANNOT_CANCEL_STATUS",
            "message": f"Order '{order.id}' cannot be cancelled once status is '{order.status}'.",
        }

    prev = order.status
    order.status = "CANCELLED"
    order.cancel_reason = (reason or "Cancelled by user").strip()
    db.add(
        OrderEvent(
            order_id=order.id, from_status=prev, to_status="CANCELLED", note=order.cancel_reason
        )
    )
    await db.commit()
    return {
        "ok": True,
        "order_id": order.id,
        "status": "CANCELLED",
        "previous_status": prev,
        "reason": order.cancel_reason,
    }

"""Cart service with code-level allergen, diet, closed-restaurant, and single-restaurant enforcement."""

from __future__ import annotations

from typing import Any

from sqlalchemy import delete, select
from sqlalchemy.ext.asyncio import AsyncSession
from sqlalchemy.orm import selectinload

from app.guardrails.budget import compute_order_totals, evaluate_budget_rules
from app.guardrails.dietary import evaluate_dish_safety
from app.models.audit import GuardrailEvent
from app.models.catalog import Dish, Restaurant
from app.models.order import Cart, CartItem
from app.models.user import User
from app.services.catalog import find_safe_alternatives


async def _log_guardrail(
    db: AsyncSession, user_id: str, tool_name: str, rule_code: str, details: dict[str, Any]
) -> None:
    db.add(
        GuardrailEvent(
            user_id=user_id,
            tool_name=tool_name,
            rule_code=rule_code,
            details_json=details,
        )
    )
    await db.commit()


async def _get_or_create_cart(db: AsyncSession, user_id: str) -> Cart:
    stmt = (
        select(Cart)
        .options(selectinload(Cart.items).selectinload(CartItem.dish))
        .where(Cart.user_id == user_id)
        .execution_options(populate_existing=True)
    )
    cart = (await db.execute(stmt)).scalar_one_or_none()
    if cart is None:
        cart = Cart(user_id=user_id, restaurant_id=None)
        db.add(cart)
        await db.commit()
        cart = (await db.execute(stmt)).scalar_one()
    return cart


async def view_cart(db: AsyncSession, user: User) -> dict[str, Any]:
    cart = await _get_or_create_cart(db, user.id)
    restaurant = await db.get(Restaurant, cart.restaurant_id) if cart.restaurant_id else None

    items_out: list[dict[str, Any]] = []
    warnings: list[str] = []
    subtotal = 0

    for ci in sorted(cart.items, key=lambda x: x.dish_id):
        dish = ci.dish
        line_total = dish.price * ci.quantity
        subtotal += line_total
        is_safe, flags, _ = evaluate_dish_safety(
            user_diet=user.diet,
            user_allergens=user.allergens,
            veg_type=dish.veg_type,
            jain_friendly=dish.jain_friendly,
            dish_allergens=dish.allergens,
            dish_name=dish.name,
        )
        if not is_safe:
            warnings.append(f"{dish.name} ({dish.id}): {', '.join(flags)}")
        items_out.append(
            {
                "dish_id": dish.id,
                "name": dish.name,
                "quantity": ci.quantity,
                "unit_price": dish.price,
                "line_total": line_total,
                "veg_type": dish.veg_type,
                "jain_friendly": dish.jain_friendly,
                "spice_level": dish.spice_level,
                "allergens": dish.allergens,
                "is_safe": is_safe,
            }
        )

    totals = compute_order_totals(subtotal)
    budget = evaluate_budget_rules(totals["total_inr"], user.default_budget)
    if budget["budget_warning"]:
        warnings.append(str(budget["budget_warning"]))
    if restaurant and not restaurant.is_open:
        warnings.append(f"{restaurant.name} is currently closed and cannot accept orders.")

    return {
        "ok": True,
        "cart_id": cart.id,
        "restaurant_id": cart.restaurant_id,
        "restaurant_name": restaurant.name if restaurant else None,
        "is_open": restaurant.is_open if restaurant else None,
        "items": items_out,
        "item_count": sum(i["quantity"] for i in items_out),
        **totals,
        "warnings": warnings,
    }


async def add_to_cart(
    db: AsyncSession,
    user: User,
    *,
    dish_id: str,
    quantity: int = 1,
    replace_cart_if_different_restaurant: bool = False,
    tool_name: str = "add_to_cart",
) -> dict[str, Any]:
    if quantity < 1 or quantity > 50:
        return {"ok": False, "error_code": "INVALID_QUANTITY", "message": "Quantity must be between 1 and 50."}

    dish = await db.get(Dish, dish_id.strip().upper())
    if not dish or not dish.is_available:
        return {
            "ok": False,
            "error_code": "DISH_NOT_FOUND",
            "message": f"Dish '{dish_id}' was not found or is unavailable.",
        }

    restaurant = await db.get(Restaurant, dish.restaurant_id)
    if not restaurant or not restaurant.is_open:
        await _log_guardrail(
            db, user.id, tool_name, "CLOSED_RESTAURANT",
            {"dish_id": dish.id, "restaurant_id": dish.restaurant_id},
        )
        return {
            "ok": False,
            "error_code": "RESTAURANT_CLOSED",
            "message": f"'{restaurant.name if restaurant else dish.restaurant_id}' is currently closed.",
        }

    # HARD GUARDRAIL: Independent allergen + diet safety check
    is_safe, safety_flags, error_code = evaluate_dish_safety(
        user_diet=user.diet,
        user_allergens=user.allergens,
        veg_type=dish.veg_type,
        jain_friendly=dish.jain_friendly,
        dish_allergens=dish.allergens,
        dish_name=dish.name,
    )
    if not is_safe:
        alts = await find_safe_alternatives(
            db, user,
            restaurant_id=restaurant.id,
            cuisine=restaurant.cuisine,
            exclude_dish_id=dish.id,
            limit=3,
        )
        await _log_guardrail(
            db, user.id, tool_name, error_code or "SAFETY_BLOCK",
            {"dish_id": dish.id, "dish_name": dish.name, "flags": safety_flags},
        )
        return {
            "ok": False,
            "error_code": error_code,
            "message": f"Blocked adding '{dish.name}' ({dish.id}): {'; '.join(safety_flags)}.",
            "safety_flags": safety_flags,
            "safe_alternatives": alts,
        }

    cart = await _get_or_create_cart(db, user.id)
    if cart.restaurant_id and cart.restaurant_id != restaurant.id and cart.items:
        if not replace_cart_if_different_restaurant:
            return {
                "ok": False,
                "error_code": "DIFFERENT_RESTAURANT",
                "message": (
                    f"Your cart already has items from '{cart.restaurant_id}'. "
                    f"Pass replace_cart_if_different_restaurant=true to switch to '{restaurant.name}'."
                ),
            }
        await db.execute(delete(CartItem).where(CartItem.cart_id == cart.id))
        cart.items.clear()

    cart.restaurant_id = restaurant.id
    existing = next((ci for ci in cart.items if ci.dish_id == dish.id), None)
    if existing:
        existing.quantity = min(50, existing.quantity + quantity)
        existing.unit_price = dish.price
    else:
        db.add(
            CartItem(
                cart_id=cart.id,
                dish_id=dish.id,
                quantity=quantity,
                unit_price=dish.price,
            )
        )
    await db.commit()
    return await view_cart(db, user)


async def update_cart_item(
    db: AsyncSession,
    user: User,
    *,
    dish_id: str,
    quantity: int,
) -> dict[str, Any]:
    if quantity < 0 or quantity > 50:
        return {"ok": False, "error_code": "INVALID_QUANTITY", "message": "Quantity must be 0..50."}
    cart = await _get_or_create_cart(db, user.id)
    target = next((ci for ci in cart.items if ci.dish_id == dish_id.strip().upper()), None)
    if not target:
        return {"ok": False, "error_code": "ITEM_NOT_IN_CART", "message": f"Dish '{dish_id}' is not in your cart."}

    if quantity == 0:
        await db.delete(target)
        if len(cart.items) <= 1:
            cart.restaurant_id = None
    else:
        target.quantity = quantity
        target.unit_price = target.dish.price
    await db.commit()
    return await view_cart(db, user)


async def clear_cart(db: AsyncSession, user: User) -> dict[str, Any]:
    cart = await _get_or_create_cart(db, user.id)
    await db.execute(delete(CartItem).where(CartItem.cart_id == cart.id))
    cart.restaurant_id = None
    await db.commit()
    return await view_cart(db, user)

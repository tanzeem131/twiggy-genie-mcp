"""Cart REST endpoints reusing the exact same service + guardrails as MCP."""

from __future__ import annotations

from fastapi import APIRouter, Depends, HTTPException
from sqlalchemy.ext.asyncio import AsyncSession

from app.auth.dependencies import get_current_user
from app.database import get_db
from app.models.user import User
from app.schemas.commerce import AddToCartRequest, UpdateCartItemRequest
from app.services import cart as cart_svc

router = APIRouter(prefix="/api/cart", tags=["cart"])


@router.get("")
async def get_cart(user: User = Depends(get_current_user), db: AsyncSession = Depends(get_db)):
    return await cart_svc.view_cart(db, user)


@router.post("/items")
async def add_cart_item(
    body: AddToCartRequest,
    user: User = Depends(get_current_user),
    db: AsyncSession = Depends(get_db),
):
    res = await cart_svc.add_to_cart(
        db,
        user,
        dish_id=body.dish_id,
        quantity=body.quantity,
        replace_cart_if_different_restaurant=body.replace_cart_if_different_restaurant,
        tool_name="rest.add_to_cart",
    )
    if not res.get("ok"):
        raise HTTPException(status_code=400, detail=res)
    return res


@router.patch("/items/{dish_id}")
async def patch_cart_item(
    dish_id: str,
    body: UpdateCartItemRequest,
    user: User = Depends(get_current_user),
    db: AsyncSession = Depends(get_db),
):
    res = await cart_svc.update_cart_item(db, user, dish_id=dish_id, quantity=body.quantity)
    if not res.get("ok"):
        raise HTTPException(status_code=400, detail=res)
    return res


@router.delete("/items/{dish_id}")
async def remove_cart_item(
    dish_id: str,
    user: User = Depends(get_current_user),
    db: AsyncSession = Depends(get_db),
):
    res = await cart_svc.update_cart_item(db, user, dish_id=dish_id, quantity=0)
    if not res.get("ok"):
        raise HTTPException(status_code=404, detail=res)
    return res


@router.delete("")
async def empty_cart(user: User = Depends(get_current_user), db: AsyncSession = Depends(get_db)):
    return await cart_svc.clear_cart(db, user)

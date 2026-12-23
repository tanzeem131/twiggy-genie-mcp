"""Authenticated user profile endpoints."""

from __future__ import annotations

from fastapi import APIRouter, Depends
from sqlalchemy.ext.asyncio import AsyncSession

from app.auth.dependencies import get_current_user, resolve_city_defaults
from app.database import get_db
from app.guardrails.dietary import normalize_allergens
from app.models.user import User
from app.schemas.auth import ProfileUpdateRequest, UserProfileResponse
from app.services.memory import get_user_usual

router = APIRouter(prefix="/api/profile", tags=["profile"])


@router.get("", response_model=UserProfileResponse)
async def get_profile(user: User = Depends(get_current_user)):
    return UserProfileResponse.model_validate(user)


@router.put("", response_model=UserProfileResponse)
async def update_profile(
    body: ProfileUpdateRequest,
    user: User = Depends(get_current_user),
    db: AsyncSession = Depends(get_db),
):
    if body.full_name is not None:
        user.full_name = body.full_name
    if body.diet is not None:
        user.diet = body.diet
    if body.allergens is not None:
        user.allergens = normalize_allergens(body.allergens)
    if body.city is not None:
        city, lat, lng, addr = resolve_city_defaults(body.city)
        user.city = city
        if body.lat is None:
            user.lat = lat
        if body.lng is None:
            user.lng = lng
        if body.address is None:
            user.address = addr
    if body.address is not None:
        user.address = body.address
    if body.lat is not None:
        user.lat = body.lat
    if body.lng is not None:
        user.lng = body.lng
    if body.default_budget is not None:
        user.default_budget = body.default_budget

    await db.commit()
    await db.refresh(user)
    return UserProfileResponse.model_validate(user)


@router.get("/usual")
async def get_usual_orders(
    user: User = Depends(get_current_user),
    db: AsyncSession = Depends(get_db),
):
    return {"items": await get_user_usual(db, user.id)}

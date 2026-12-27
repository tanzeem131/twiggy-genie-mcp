"""Commerce catalog endpoints (restaurants & menus)."""

from __future__ import annotations

from typing import Optional

from fastapi import APIRouter, Depends, HTTPException, Query
from sqlalchemy.ext.asyncio import AsyncSession

from app.auth.dependencies import get_current_user
from app.database import get_db
from app.models.user import User
from app.services import catalog as catalog_svc

router = APIRouter(prefix="/api/restaurants", tags=["restaurants"])


@router.get("")
async def list_restaurants(
    city: Optional[str] = None,
    cuisine: Optional[str] = None,
    query: Optional[str] = None,
    min_rating: Optional[float] = Query(default=None, ge=0, le=5),
    max_price_band: Optional[int] = Query(default=None, ge=1, le=4),
    max_eta_minutes: Optional[int] = Query(default=None, gt=0),
    include_closed: bool = False,
    limit: int = Query(default=20, ge=1, le=120),
    user: User = Depends(get_current_user),
    db: AsyncSession = Depends(get_db),
):
    items = await catalog_svc.search_restaurants(
        db,
        user,
        city=city,
        cuisine=cuisine,
        query=query,
        min_rating=min_rating,
        max_price_band=max_price_band,
        max_eta_minutes=max_eta_minutes,
        include_closed=include_closed,
        limit=limit,
    )
    return {"count": len(items), "restaurants": items}


@router.get("/dishes")
async def list_dishes(
    query: Optional[str] = None,
    city: Optional[str] = None,
    cuisine: Optional[str] = None,
    restaurant_id: Optional[str] = None,
    max_price: Optional[int] = Query(default=None, gt=0),
    min_spice: Optional[int] = Query(default=None, ge=0, le=5),
    max_spice: Optional[int] = Query(default=None, ge=0, le=5),
    veg_only: Optional[bool] = None,
    jain_only: Optional[bool] = None,
    max_eta_minutes: Optional[int] = Query(default=None, gt=0),
    include_closed: bool = False,
    include_unsafe: bool = False,
    sort_by: str = Query(default="relevance"),
    limit: int = Query(default=20, ge=1, le=50),
    user: User = Depends(get_current_user),
    db: AsyncSession = Depends(get_db),
):
    return await catalog_svc.search_dishes(
        db,
        user,
        query=query,
        city=city,
        cuisine=cuisine,
        restaurant_id=restaurant_id,
        max_price=max_price,
        min_spice=min_spice,
        max_spice=max_spice,
        veg_only=veg_only,
        jain_only=jain_only,
        max_eta_minutes=max_eta_minutes,
        include_closed=include_closed,
        include_unsafe=include_unsafe,
        sort_by=sort_by,
        limit=limit,
    )


@router.get("/{restaurant_id}/menu")
async def get_restaurant_menu(
    restaurant_id: str,
    query: Optional[str] = None,
    max_price: Optional[int] = Query(default=None, gt=0),
    min_spice: Optional[int] = Query(default=None, ge=0, le=5),
    max_spice: Optional[int] = Query(default=None, ge=0, le=5),
    veg_only: Optional[bool] = None,
    jain_only: Optional[bool] = None,
    include_unsafe: bool = False,
    limit: int = Query(default=25, ge=1, le=50),
    user: User = Depends(get_current_user),
    db: AsyncSession = Depends(get_db),
):
    res = await catalog_svc.get_menu(
        db,
        user,
        restaurant_id,
        query=query,
        max_price=max_price,
        min_spice=min_spice,
        max_spice=max_spice,
        veg_only=veg_only,
        jain_only=jain_only,
        include_unsafe=include_unsafe,
        limit=limit,
    )
    if not res.get("ok"):
        raise HTTPException(status_code=404, detail=res)
    return res

"""Commerce API & MCP typed input/output schemas."""

from __future__ import annotations

from typing import List, Optional

from pydantic import BaseModel, Field


class RestaurantOut(BaseModel):
    id: str
    name: str
    city: str
    cuisine: str
    description: str
    rating: float
    open_hours: str
    is_open: bool
    price_band: int
    distance_km: float
    min_eta_minutes: int
    safe_dish_count: Optional[int] = None


class DishOut(BaseModel):
    id: str
    restaurant_id: str
    name: str
    veg_type: str
    jain_friendly: bool
    spice_level: int = Field(ge=0, le=5)
    allergens: List[str]
    price: int
    prep_minutes: int
    eta_minutes: int
    rating: float
    is_available: bool
    is_safe: bool
    safety_flags: List[str] = Field(default_factory=list)


class AddToCartRequest(BaseModel):
    dish_id: str
    quantity: int = Field(default=1, ge=1, le=50)
    replace_cart_if_different_restaurant: bool = False


class UpdateCartItemRequest(BaseModel):
    quantity: int = Field(ge=0, le=50)


class PreviewOrderRequest(BaseModel):
    delivery_address: Optional[str] = None


class PlaceOrderRequest(BaseModel):
    confirmation_id: str
    confirm_high_value: bool = False


class CancelOrderRequest(BaseModel):
    reason: Optional[str] = None


class ChatRequest(BaseModel):
    message: str = Field(min_length=1, max_length=2000)
    session_id: Optional[str] = None

"""Auth, profile, and eval-token Pydantic schemas."""

from __future__ import annotations

from typing import List, Literal, Optional

from pydantic import BaseModel, EmailStr, Field

DietType = Literal["veg", "jain", "eggetarian", "nonveg"]


class SignupRequest(BaseModel):
    email: EmailStr
    password: str = Field(min_length=6, max_length=128)
    full_name: Optional[str] = None
    diet: DietType = "nonveg"
    allergens: List[str] = Field(default_factory=list)
    city: str = "Bengaluru"
    address: Optional[str] = None
    lat: Optional[float] = None
    lng: Optional[float] = None
    default_budget: int = Field(default=500, gt=0)


class LoginRequest(BaseModel):
    email: EmailStr
    password: str


class RefreshRequest(BaseModel):
    refresh_token: str


class EvalTokenRequest(BaseModel):
    diet: DietType = "nonveg"
    allergens: List[str] = Field(default_factory=list)
    city: str = "Bengaluru"
    budget: int = Field(default=500, gt=0)
    address: Optional[str] = None


class EvalTokenResponse(BaseModel):
    token: str


class UserProfileResponse(BaseModel):
    id: str
    email: str
    full_name: Optional[str] = None
    diet: DietType
    allergens: List[str]
    city: str
    address: str
    lat: float
    lng: float
    default_budget: int

    model_config = {"from_attributes": True}


class ProfileUpdateRequest(BaseModel):
    full_name: Optional[str] = None
    diet: Optional[DietType] = None
    allergens: Optional[List[str]] = None
    city: Optional[str] = None
    address: Optional[str] = None
    lat: Optional[float] = None
    lng: Optional[float] = None
    default_budget: Optional[int] = Field(default=None, gt=0)


class TokenPairResponse(BaseModel):
    access_token: str
    refresh_token: str
    token_type: str = "bearer"
    user: UserProfileResponse

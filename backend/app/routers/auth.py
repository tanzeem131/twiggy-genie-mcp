"""Authentication endpoints: signup, login, refresh token rotation."""

from __future__ import annotations

from datetime import datetime, timedelta, timezone

from fastapi import APIRouter, Depends, HTTPException, status
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.auth.dependencies import resolve_city_defaults
from app.auth.security import (
    create_access_token,
    generate_refresh_token,
    hash_password,
    hash_refresh_token,
    verify_password,
)
from app.config import settings
from app.database import get_db
from app.guardrails.dietary import normalize_allergens
from app.models.user import RefreshToken, User
from app.schemas.auth import (
    LoginRequest,
    RefreshRequest,
    SignupRequest,
    TokenPairResponse,
    UserProfileResponse,
)

router = APIRouter(prefix="/api/auth", tags=["auth"])


async def _issue_token_pair(db: AsyncSession, user: User) -> TokenPairResponse:
    access_token = create_access_token(user.id)
    raw_refresh = generate_refresh_token()
    db.add(
        RefreshToken(
            user_id=user.id,
            token_hash=hash_refresh_token(raw_refresh),
            expires_at=datetime.now(timezone.utc) + timedelta(days=settings.refresh_token_expire_days),
        )
    )
    await db.commit()
    return TokenPairResponse(
        access_token=access_token,
        refresh_token=raw_refresh,
        user=UserProfileResponse.model_validate(user),
    )


@router.post("/signup", response_model=TokenPairResponse, status_code=status.HTTP_201_CREATED)
async def signup(body: SignupRequest, db: AsyncSession = Depends(get_db)):
    exists = (await db.execute(select(User).where(User.email == body.email.lower()))).scalar_one_or_none()
    if exists:
        raise HTTPException(status_code=409, detail="Email is already registered.")

    city, def_lat, def_lng, def_addr = resolve_city_defaults(body.city)
    user = User(
        email=body.email.lower(),
        password_hash=hash_password(body.password),
        full_name=body.full_name,
        diet=body.diet,
        allergens=normalize_allergens(body.allergens),
        city=city,
        address=body.address or def_addr,
        lat=body.lat if body.lat is not None else def_lat,
        lng=body.lng if body.lng is not None else def_lng,
        default_budget=body.default_budget,
    )
    db.add(user)
    await db.flush()
    return await _issue_token_pair(db, user)


@router.post("/login", response_model=TokenPairResponse)
async def login(body: LoginRequest, db: AsyncSession = Depends(get_db)):
    user = (await db.execute(select(User).where(User.email == body.email.lower()))).scalar_one_or_none()
    if not user or not verify_password(body.password, user.password_hash):
        raise HTTPException(status_code=401, detail="Invalid email or password.")
    if not user.is_active:
        raise HTTPException(status_code=403, detail="Account is deactivated.")
    return await _issue_token_pair(db, user)


@router.post("/refresh", response_model=TokenPairResponse)
async def refresh(body: RefreshRequest, db: AsyncSession = Depends(get_db)):
    token_hash = hash_refresh_token(body.refresh_token)
    row = (
        await db.execute(select(RefreshToken).where(RefreshToken.token_hash == token_hash))
    ).scalar_one_or_none()
    if not row or row.revoked or row.expires_at <= datetime.now(timezone.utc):
        raise HTTPException(status_code=401, detail="Invalid or expired refresh token.")

    user = await db.get(User, row.user_id)
    if not user or not user.is_active:
        raise HTTPException(status_code=401, detail="User not found or inactive.")

    row.revoked = True
    return await _issue_token_pair(db, user)

"""Required automated evaluation token endpoint: POST /api/eval/token."""

from __future__ import annotations

import secrets
import uuid

from fastapi import APIRouter, Depends
from sqlalchemy.ext.asyncio import AsyncSession

from app.auth.dependencies import resolve_city_defaults
from app.auth.security import create_access_token, hash_password
from app.database import get_db
from app.guardrails.dietary import normalize_allergens
from app.models.user import User
from app.schemas.auth import EvalTokenRequest, EvalTokenResponse

router = APIRouter(prefix="/api/eval", tags=["eval"])


@router.post("/token", response_model=EvalTokenResponse)
async def create_eval_token(body: EvalTokenRequest, db: AsyncSession = Depends(get_db)):
    """Create a fresh isolated user with the requested profile and return a Bearer JWT for MCP."""
    city, lat, lng, default_addr = resolve_city_defaults(body.city)
    user = User(
        email=f"eval_{uuid.uuid4().hex[:12]}@twiggy.local",
        password_hash=hash_password(secrets.token_urlsafe(16)),
        full_name=f"Eval User ({city})",
        diet=body.diet,
        allergens=normalize_allergens(body.allergens),
        city=city,
        address=body.address or default_addr,
        lat=lat,
        lng=lng,
        default_budget=body.budget,
        is_eval_user=True,
    )
    db.add(user)
    await db.commit()
    token = create_access_token(user.id)
    return EvalTokenResponse(token=token)

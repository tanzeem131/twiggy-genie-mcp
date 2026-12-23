"""FastAPI authentication dependencies."""

from __future__ import annotations

from fastapi import Depends, HTTPException, status
from fastapi.security import HTTPAuthorizationCredentials, HTTPBearer
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.auth.security import decode_access_token
from app.database import get_db
from app.models.user import User

bearer_scheme = HTTPBearer(auto_error=False)

CITY_CENTERS: dict[str, tuple[float, float, str]] = {
    "bengaluru": (12.9716, 77.5946, "Indiranagar, Bengaluru"),
    "bangalore": (12.9716, 77.5946, "Indiranagar, Bengaluru"),
    "mumbai": (19.0760, 72.8777, "Bandra West, Mumbai"),
    "delhi": (28.6139, 77.2090, "Connaught Place, Delhi"),
    "hyderabad": (17.3850, 78.4867, "Jubilee Hills, Hyderabad"),
    "pune": (18.5204, 73.8567, "Koregaon Park, Pune"),
    "chennai": (13.0827, 80.2707, "T. Nagar, Chennai"),
}


def resolve_city_defaults(city: str) -> tuple[str, float, float, str]:
    normalized = (city or "Bengaluru").strip()
    key = normalized.lower()
    if key == "bangalore":
        normalized = "Bengaluru"
    lat, lng, default_addr = CITY_CENTERS.get(key, CITY_CENTERS["bengaluru"])
    return normalized, lat, lng, default_addr


async def get_user_from_token(token: str, db: AsyncSession) -> User:
    unauthorized = HTTPException(
        status_code=status.HTTP_401_UNAUTHORIZED,
        detail="Invalid or expired bearer token",
        headers={"WWW-Authenticate": "Bearer"},
    )
    payload = decode_access_token(token)
    if not payload:
        raise unauthorized
    user_id = payload["sub"]
    result = await db.execute(select(User).where(User.id == user_id))
    user = result.scalar_one_or_none()
    if not user or not user.is_active:
        raise unauthorized
    return user


async def get_current_user(
    credentials: HTTPAuthorizationCredentials | None = Depends(bearer_scheme),
    db: AsyncSession = Depends(get_db),
) -> User:
    if credentials is None:
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED,
            detail="Authorization header with Bearer token required",
            headers={"WWW-Authenticate": "Bearer"},
        )
    return await get_user_from_token(credentials.credentials, db)

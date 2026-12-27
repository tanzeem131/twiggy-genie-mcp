"""Async SQLAlchemy 2.0 engine, session factory, and schema initializer."""

from __future__ import annotations

from collections.abc import AsyncGenerator

from sqlalchemy import text
from sqlalchemy.ext.asyncio import AsyncSession, async_sessionmaker, create_async_engine
from sqlalchemy.orm import DeclarativeBase
from sqlalchemy.pool import AsyncAdaptedQueuePool

from app.config import settings

_connect_args: dict = {}
if "-pooler" in settings.database_url or ":6543/" in settings.database_url:
    # Neon / Supabase PgBouncer transaction poolers do not persist prepared statements
    _connect_args["statement_cache_size"] = 0

engine = create_async_engine(
    settings.database_url,
    echo=False,
    poolclass=AsyncAdaptedQueuePool,
    pool_size=10,
    max_overflow=10,
    pool_pre_ping=True,
    pool_recycle=600,
    connect_args=_connect_args,
)

AsyncSessionLocal = async_sessionmaker(
    bind=engine,
    class_=AsyncSession,
    expire_on_commit=False,
    autoflush=False,
)


class Base(DeclarativeBase):
    pass


async def get_db() -> AsyncGenerator[AsyncSession, None]:
    async with AsyncSessionLocal() as session:
        yield session


async def init_db() -> None:
    """Create pg_trgm extension (when on Postgres) and all ORM tables."""
    import app.models  # noqa: F401 — register all models on Base.metadata

    async with engine.begin() as conn:
        if "postgresql" in settings.database_url:
            await conn.execute(text("CREATE EXTENSION IF NOT EXISTS pg_trgm"))
        await conn.run_sync(Base.metadata.create_all)

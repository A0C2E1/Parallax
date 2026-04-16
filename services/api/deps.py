"""FastAPI dependency injection providers."""

from __future__ import annotations

import os
import uuid
from datetime import datetime, timezone
from typing import AsyncGenerator

import redis.asyncio as aioredis
from dotenv import load_dotenv
from sqlalchemy.ext.asyncio import AsyncSession

from services.db.engine import async_session_factory

load_dotenv()

REDIS_URL = os.getenv("REDIS_URL", "redis://10.0.20.3:6379/0")

_redis_pool: aioredis.Redis | None = None


async def get_db() -> AsyncGenerator[AsyncSession, None]:
    """Yield an async database session, committing on success, rolling back on error."""
    async with async_session_factory() as session:
        try:
            yield session
            await session.commit()
        except Exception:
            await session.rollback()
            raise


async def get_redis() -> aioredis.Redis:
    """Return the shared Redis connection pool."""
    global _redis_pool
    if _redis_pool is None:
        _redis_pool = aioredis.from_url(REDIS_URL, decode_responses=True)
    return _redis_pool


async def close_redis() -> None:
    """Shut down the Redis connection pool."""
    global _redis_pool
    if _redis_pool is not None:
        await _redis_pool.aclose()
        _redis_pool = None


async def get_current_sweep_id() -> str:
    """Generate a sweep ID for the current cycle.

    Format: sweep-<ISO timestamp>-<short uuid>
    """
    ts = datetime.now(timezone.utc).strftime("%Y%m%dT%H%M%SZ")
    return f"sweep-{ts}-{uuid.uuid4().hex[:8]}"

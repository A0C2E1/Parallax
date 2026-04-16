"""Database engine and session factory — production-grade connection pooling.

Connection pool tuned for Raspberry Pi 5 (8GB RAM, NVMe, PostgreSQL max_connections=100).
With 5 services connecting, allocates ~15 connections per service.

Public API (backward-compatible):
- async_engine: the SQLAlchemy async engine instance
- async_session_factory: session maker bound to the engine
- get_db(): FastAPI dependency yielding a session
- get_pool_status(): connection pool statistics
"""

import logging
import os

from dotenv import load_dotenv
from sqlalchemy.ext.asyncio import AsyncSession, async_sessionmaker, create_async_engine

load_dotenv()

logger = logging.getLogger("db_engine")

# ---------------------------------------------------------------------------
# Connection pool settings
# ---------------------------------------------------------------------------

POOL_SIZE = int(os.environ.get("DB_POOL_SIZE", "10"))
MAX_OVERFLOW = int(os.environ.get("DB_MAX_OVERFLOW", "5"))
POOL_TIMEOUT = int(os.environ.get("DB_POOL_TIMEOUT", "30"))
POOL_RECYCLE = int(os.environ.get("DB_POOL_RECYCLE", "1800"))  # 30 min
POOL_PRE_PING = True

# ---------------------------------------------------------------------------
# Database URL
# ---------------------------------------------------------------------------

DATABASE_URL = os.getenv(
    "DATABASE_URL",
    "postgresql+asyncpg://orbital:orbital_sigint_2026@10.0.20.3:5432/orbital_sigint",
)

# Ensure the URL uses the asyncpg driver
if DATABASE_URL.startswith("postgresql://"):
    DATABASE_URL = DATABASE_URL.replace("postgresql://", "postgresql+asyncpg://", 1)

# ---------------------------------------------------------------------------
# Engine (singleton)
# ---------------------------------------------------------------------------

async_engine = create_async_engine(
    DATABASE_URL,
    pool_size=POOL_SIZE,
    max_overflow=MAX_OVERFLOW,
    pool_timeout=POOL_TIMEOUT,
    pool_recycle=POOL_RECYCLE,
    pool_pre_ping=POOL_PRE_PING,
    echo=os.environ.get("SQL_ECHO", "false").lower() == "true",
    # asyncpg prepared statement cache — big speedup for repeated queries
    connect_args={
        "statement_cache_size": 100,
        "prepared_statement_cache_size": 100,
    },
)

logger.info(
    "Database engine: pool_size=%d, max_overflow=%d, recycle=%ds, pre_ping=%s",
    POOL_SIZE, MAX_OVERFLOW, POOL_RECYCLE, POOL_PRE_PING,
)

# ---------------------------------------------------------------------------
# Session factory (singleton)
# ---------------------------------------------------------------------------

async_session_factory = async_sessionmaker(
    async_engine,
    class_=AsyncSession,
    expire_on_commit=False,
)

# ---------------------------------------------------------------------------
# FastAPI dependency
# ---------------------------------------------------------------------------


async def get_db():
    """FastAPI dependency that yields an async database session.

    Commits on success, rolls back on exception. Session is always closed.
    """
    async with async_session_factory() as session:
        try:
            yield session
            await session.commit()
        except Exception:
            await session.rollback()
            raise


# ---------------------------------------------------------------------------
# Pool diagnostics
# ---------------------------------------------------------------------------


async def get_pool_status() -> dict:
    """Get connection pool statistics for health monitoring."""
    pool = async_engine.pool
    return {
        "pool_size": pool.size(),
        "checked_out": pool.checkedout(),
        "checked_in": pool.checkedin(),
        "overflow": pool.overflow(),
        "status": pool.status(),
    }

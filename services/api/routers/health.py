"""Health check endpoints — system, database, and Redis connectivity."""

from __future__ import annotations

import time
from datetime import datetime, timezone

from fastapi import APIRouter, Depends, Request
from pydantic import BaseModel
from sqlalchemy import text
from sqlalchemy.ext.asyncio import AsyncSession

from services.api.auth import Role, require_role
from services.api.deps import get_db, get_redis
from services.db import repository as repo

router = APIRouter(prefix="/api/v1/health", tags=["health"])
root_router = APIRouter(tags=["health"])


class HealthResponse(BaseModel):
    status: str
    timestamp: datetime
    database: str
    redis: str
    nodes_reporting: int


class ComponentHealth(BaseModel):
    status: str
    latency_ms: float | None = None
    detail: str | None = None


async def _check_health(db: AsyncSession) -> HealthResponse:
    """Shared health check logic for both root and /api/v1/health."""
    db_status = "ok"
    redis_status = "ok"
    nodes_online = 0

    try:
        await db.execute(text("SELECT 1"))
    except Exception:
        db_status = "error"

    try:
        r = await get_redis()
        await r.ping()
    except Exception:
        redis_status = "error"

    try:
        nodes = await repo.get_all_nodes(db)
        nodes_online = sum(1 for n in nodes if n.health_status == "online")
    except Exception:
        pass

    overall = "healthy" if db_status == "ok" and redis_status == "ok" else "degraded"

    return HealthResponse(
        status=overall,
        timestamp=datetime.now(timezone.utc),
        database=db_status,
        redis=redis_status,
        nodes_reporting=nodes_online,
    )


@root_router.get("/health", response_model=HealthResponse)
async def root_health(
    db: AsyncSession = Depends(get_db),
) -> HealthResponse:
    """Root health endpoint for Docker/K8s probes."""
    return await _check_health(db)


@router.get("/", response_model=HealthResponse,
            summary="System health overview",
            description="Overall system health: database status, Redis status, and count of online sensor nodes.")
async def system_health(
    db: AsyncSession = Depends(get_db),
) -> HealthResponse:
    return await _check_health(db)


@router.get("/db", summary="Database health",
            description="PostgreSQL connectivity probe with latency measurement, version info, and connection pool statistics.")
async def db_health(
    db: AsyncSession = Depends(get_db),
):
    """Database connectivity, latency, and connection pool status."""
    start = time.monotonic()
    try:
        result = await db.execute(text("SELECT version()"))
        version = result.scalar()
        elapsed = (time.monotonic() - start) * 1000

        from services.db.engine import get_pool_status
        pool = await get_pool_status()

        return {
            "status": "ok",
            "latency_ms": round(elapsed, 2),
            "version": version,
            "pool": pool,
        }
    except Exception as exc:
        elapsed = (time.monotonic() - start) * 1000
        return {
            "status": "error",
            "latency_ms": round(elapsed, 2),
            "detail": str(exc),
        }


@router.get("/redis", response_model=ComponentHealth,
            summary="Redis health",
            description="Redis connectivity probe with latency measurement and version info.")
async def redis_health() -> ComponentHealth:
    """Redis connectivity and latency check."""
    start = time.monotonic()
    try:
        r = await get_redis()
        info = await r.info(section="server")
        elapsed = (time.monotonic() - start) * 1000
        version = info.get("redis_version", "unknown")
        return ComponentHealth(status="ok", latency_ms=round(elapsed, 2), detail=f"Redis {version}")
    except Exception as exc:
        elapsed = (time.monotonic() - start) * 1000
        return ComponentHealth(status="error", latency_ms=round(elapsed, 2), detail=str(exc))


@router.get("/latency", summary="Pipeline latency",
            description="End-to-end latency statistics from sensor ingestion to dashboard display. Target: <5s.")
async def pipeline_latency():
    """End-to-end pipeline latency statistics (sensor → dashboard).

    Target: < 5 s for live CSI and Flipper data.
    """
    from services.shared.timing import get_latency_tracker

    return get_latency_tracker().get_stats()


@router.get("/cluster", summary="Full cluster health",
            description="Per-node health from the background monitor: reachability, service status, "
                        "latency, plus system checks (database, Redis, NFS, last sweep).")
async def cluster_health(request: Request):
    """Full cluster health status from the background monitor."""
    monitor = getattr(request.app.state, "cluster_monitor", None)
    if monitor is None:
        return {"error": "Cluster monitor not running", "nodes": {}}
    return monitor.get_status()


@router.get("/cache", summary="Cache statistics",
            description="Redis response cache hit rate, miss count, and invalidation stats.")
async def cache_stats(request: Request):
    """Response cache performance statistics."""
    cache = getattr(request.app.state, "cache", None)
    if cache is None:
        return {"error": "Cache not initialized"}
    return cache.get_stats()


@router.post("/cache/flush", summary="Flush response cache",
             description="Flush entire API response cache. Use after manual data changes or debugging.")
async def flush_cache(request: Request, _user: dict = Depends(require_role(Role.ADMIN))):
    """Flush the entire response cache."""
    cache = getattr(request.app.state, "cache", None)
    if cache is None:
        return {"error": "Cache not initialized"}
    await cache.flush_all()
    return {"status": "flushed", "message": "All cached responses cleared"}


@router.get("/queries", summary="Query performance stats",
            description="Per-query-path execution statistics: count, avg/max/min latency, slow query log.")
async def query_stats():
    """Database query performance monitoring."""
    from services.db.query_monitor import get_query_monitor
    return get_query_monitor().get_stats()


@router.post("/queries/reset", summary="Reset query stats",
             description="Clear all accumulated query performance statistics.")
async def reset_query_stats(_user: dict = Depends(require_role(Role.ADMIN))):
    """Reset query performance counters."""
    from services.db.query_monitor import get_query_monitor
    get_query_monitor().reset()
    return {"status": "reset", "message": "Query statistics cleared"}

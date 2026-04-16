"""Redis caching layer for API responses.

Caches expensive queries with configurable TTL. Cache keys are constructed from
the endpoint path and query parameters. Cache invalidation happens:
- Time-based: TTL expiry (30s for live data, 5min for aggregations)
- Event-based: sweep completion invalidates observation caches
- Manual: operator can flush cache via API

Strategy:
- GeoJSON endpoints: 30s TTL (updated every sweep cycle anyway)
- Aggregation endpoints (source health, hourly counts): 60s TTL
- Historical data: 5min TTL (rarely changes)
- Event detail: 10s TTL (operator may update status)
- Health endpoints: no cache (always fresh)
"""

import hashlib
import json
import logging
import os
from functools import wraps
from typing import Any

import redis.asyncio as aioredis
from fastapi import Request
from fastapi.responses import JSONResponse


class ResponseCache:
    """Redis-backed response cache for FastAPI endpoints."""

    def __init__(self, redis_url: str = "redis://10.0.20.3:6379/0"):
        self.redis: aioredis.Redis | None = None
        self.redis_url = redis_url
        self.logger = logging.getLogger("api_cache")
        self.prefix = "api_cache:"
        self._stats = {"hits": 0, "misses": 0, "sets": 0, "invalidations": 0}

    async def connect(self):
        """Connect to Redis."""
        self.redis = aioredis.from_url(self.redis_url, decode_responses=True)
        self.logger.info("Response cache connected")

    async def close(self):
        """Close Redis connection."""
        if self.redis:
            await self.redis.aclose()

    def _make_key(self, path: str, params: dict) -> str:
        """Build cache key from path and sorted query params."""
        param_str = "&".join(
            f"{k}={v}" for k, v in sorted(params.items()) if v is not None and v != ""
        )
        raw = f"{path}?{param_str}" if param_str else path
        key_hash = hashlib.md5(raw.encode()).hexdigest()[:12]
        path_part = path.strip("/").replace("/", ":")
        return f"{self.prefix}{path_part}:{key_hash}"

    async def get(self, path: str, params: dict) -> str | None:
        """Get cached response. Returns None on miss."""
        if not self.redis:
            return None
        try:
            key = self._make_key(path, params)
            cached = await self.redis.get(key)
            if cached:
                self._stats["hits"] += 1
                return cached
            self._stats["misses"] += 1
            return None
        except Exception:
            return None

    async def set(self, path: str, params: dict, response_body: str, ttl_seconds: int = 30):
        """Cache a response body with TTL."""
        if not self.redis:
            return
        try:
            key = self._make_key(path, params)
            await self.redis.setex(key, ttl_seconds, response_body)
            self._stats["sets"] += 1
        except Exception:
            pass

    async def invalidate_pattern(self, pattern: str):
        """Invalidate all keys matching a glob pattern."""
        if not self.redis:
            return
        try:
            full_pattern = f"{self.prefix}{pattern}"
            keys = []
            async for key in self.redis.scan_iter(match=full_pattern):
                keys.append(key)
            if keys:
                await self.redis.delete(*keys)
                self._stats["invalidations"] += len(keys)
                self.logger.debug("Invalidated %d keys matching %s", len(keys), pattern)
        except Exception:
            pass

    async def invalidate_sweep(self):
        """Invalidate all caches that depend on sweep data."""
        await self.invalidate_pattern("api:v1:geojson:*")
        await self.invalidate_pattern("api:v1:observations:*")
        await self.invalidate_pattern("api:v1:events:*")
        await self.invalidate_pattern("api:v1:sweeps:*")
        await self.invalidate_pattern("api:v1:rules:*")
        await self.invalidate_pattern("api:v1:sdr:*")

    async def flush_all(self):
        """Flush entire API cache."""
        if not self.redis:
            return
        keys = []
        async for key in self.redis.scan_iter(match=f"{self.prefix}*"):
            keys.append(key)
        if keys:
            await self.redis.delete(*keys)
        self._stats = {"hits": 0, "misses": 0, "sets": 0, "invalidations": 0}

    def get_stats(self) -> dict:
        """Cache performance statistics."""
        total = self._stats["hits"] + self._stats["misses"]
        return {
            **self._stats,
            "total_requests": total,
            "hit_rate": round(self._stats["hits"] / total, 3) if total > 0 else 0,
        }


# ---------------------------------------------------------------------------
# Singleton accessor
# ---------------------------------------------------------------------------

_cache: ResponseCache | None = None


def get_cache() -> ResponseCache:
    """Get or create the singleton ResponseCache."""
    global _cache
    if _cache is None:
        _cache = ResponseCache(
            redis_url=os.environ.get("REDIS_URL", "redis://10.0.20.3:6379/0")
        )
    return _cache


# ---------------------------------------------------------------------------
# Decorator for cached endpoints
# ---------------------------------------------------------------------------


def cached_endpoint(ttl_seconds: int = 30):
    """Decorator that caches FastAPI endpoint JSON responses in Redis.

    The endpoint function must accept a `request: Request` parameter
    (used to extract path and query params for cache key construction).

    Returns a JSONResponse with X-Cache: HIT header on cache hits.
    """
    def decorator(func):
        @wraps(func)
        async def wrapper(*args, **kwargs):
            # Find the Request object
            request = kwargs.get("request")
            if not request:
                for arg in args:
                    if isinstance(arg, Request):
                        request = arg
                        break

            cache = get_cache()
            if not cache.redis or not request:
                return await func(*args, **kwargs)

            path = request.url.path
            params = dict(request.query_params)

            # Try cache
            cached = await cache.get(path, params)
            if cached is not None:
                try:
                    data = json.loads(cached)
                    return JSONResponse(
                        content=data,
                        headers={"X-Cache": "HIT"},
                    )
                except json.JSONDecodeError:
                    pass

            # Execute the actual endpoint
            result = await func(*args, **kwargs)

            # Cache the result if it's JSON-serializable
            try:
                if isinstance(result, JSONResponse):
                    body = result.body.decode() if isinstance(result.body, bytes) else str(result.body)
                    await cache.set(path, params, body, ttl_seconds)
                elif isinstance(result, (dict, list)):
                    body = json.dumps(result, default=str)
                    await cache.set(path, params, body, ttl_seconds)
            except Exception:
                pass

            return result

        return wrapper
    return decorator

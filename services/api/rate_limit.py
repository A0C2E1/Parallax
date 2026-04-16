"""Per-key and per-IP API rate limiting using Redis sliding windows.

Rate limits by role:

- **Anonymous** (no API key): 60 requests / minute
- **Viewer**: 300 requests / minute
- **Operator**: 600 requests / minute
- **Admin**: unlimited

Implementation uses Redis sorted sets as sliding-window counters.  Each
request adds its timestamp to the set; expired entries are pruned on every
check.  This gives accurate per-second resolution without the burst issues
of fixed-window counters.

Rate limit headers are added to every response:

- ``X-RateLimit-Limit``: requests allowed per window
- ``X-RateLimit-Remaining``: requests remaining in current window
- ``X-RateLimit-Reset``: Unix timestamp when the window resets

Failures are fail-open: if Redis is unreachable, requests are allowed
through (availability > enforcement for an internal cluster).
"""

from __future__ import annotations

import logging
import os
import time

from fastapi import Request
from starlette.middleware.base import BaseHTTPMiddleware
from starlette.responses import JSONResponse

logger = logging.getLogger("rate_limiter")


# ---------------------------------------------------------------------------
# Configuration
# ---------------------------------------------------------------------------

# Requests per window, keyed by role name.
# 0 = unlimited (no enforcement).
_DEFAULT_LIMITS: dict[str, int] = {
    "anonymous": 60,
    "viewer": 300,
    "operator": 600,
    "admin": 0,
}

_WINDOW_SECONDS = 60

# Paths excluded from rate limiting (monitoring probes, docs)
_SKIP_PREFIXES = (
    "/health",
    "/docs",
    "/redoc",
    "/openapi.json",
)


# ---------------------------------------------------------------------------
# Rate limiter core
# ---------------------------------------------------------------------------


class RateLimiter:
    """Redis-backed sliding window rate limiter.

    Each unique ``identifier`` (user name or ``ip:<address>``) gets its own
    sorted set in Redis, keyed as ``ratelimit:{identifier}``.  Members are
    request timestamps; the set is pruned of entries outside the sliding
    window on every check.
    """

    def __init__(self) -> None:
        self.enabled: bool = (
            os.environ.get("RATE_LIMITING_ENABLED", "true").lower() == "true"
        )
        self.limits: dict[str, int] = dict(_DEFAULT_LIMITS)

        # Allow per-role override via environment
        for role in ("anonymous", "viewer", "operator", "admin"):
            env_key = f"RATE_LIMIT_{role.upper()}"
            env_val = os.environ.get(env_key)
            if env_val is not None:
                self.limits[role] = int(env_val)

    # ------------------------------------------------------------------
    # Redis access (reuses the deps pool)
    # ------------------------------------------------------------------

    @staticmethod
    async def _get_redis():
        """Return the shared Redis pool from ``services.api.deps``."""
        from services.api.deps import get_redis

        return await get_redis()

    # ------------------------------------------------------------------
    # Core check
    # ------------------------------------------------------------------

    async def check(
        self, identifier: str, role: str,
    ) -> tuple[bool, dict[str, str]]:
        """Check whether a request is within its rate limit.

        Args:
            identifier: Unique key — authenticated user name or ``ip:<addr>``.
            role:       Role string (``anonymous``, ``viewer``, ``operator``,
                        ``admin``).

        Returns:
            ``(allowed, headers)`` where *headers* is a dict of
            ``X-RateLimit-*`` response headers.
        """
        if not self.enabled:
            return True, {}

        role_key = role.value if hasattr(role, "value") else str(role)
        limit = self.limits.get(role_key, self.limits["anonymous"])

        if limit == 0:
            return True, {"X-RateLimit-Limit": "unlimited"}

        now = time.time()
        window_start = now - _WINDOW_SECONDS
        redis_key = f"ratelimit:{identifier}"

        try:
            redis = await self._get_redis()
            pipe = redis.pipeline()

            # 1. Remove timestamps outside the window
            pipe.zremrangebyscore(redis_key, 0, window_start)
            # 2. Add the current request timestamp
            pipe.zadd(redis_key, {f"{now:.6f}": now})
            # 3. Count requests in the window
            pipe.zcard(redis_key)
            # 4. Set key expiry slightly beyond the window
            pipe.expire(redis_key, _WINDOW_SECONDS + 10)

            results = await pipe.execute()
            request_count: int = results[2]
            remaining = max(0, limit - request_count)
            reset_at = int(now) + _WINDOW_SECONDS

            headers = {
                "X-RateLimit-Limit": str(limit),
                "X-RateLimit-Remaining": str(remaining),
                "X-RateLimit-Reset": str(reset_at),
            }

            if request_count > limit:
                retry_after = _WINDOW_SECONDS
                headers["Retry-After"] = str(retry_after)
                return False, headers

            return True, headers

        except Exception as exc:
            # Fail open — Redis down should not block requests
            logger.debug("Rate limit check failed (allowing request): %s", exc)
            return True, {}


# ---------------------------------------------------------------------------
# Singleton
# ---------------------------------------------------------------------------

_limiter: RateLimiter | None = None


def get_rate_limiter() -> RateLimiter:
    """Return the module-level RateLimiter singleton."""
    global _limiter
    if _limiter is None:
        _limiter = RateLimiter()
    return _limiter


# ---------------------------------------------------------------------------
# Middleware
# ---------------------------------------------------------------------------


class RateLimitMiddleware(BaseHTTPMiddleware):
    """Starlette middleware that enforces per-key / per-IP rate limits.

    Reads user context from ``request.state.user`` (set by the auth
    middleware).  Rate limit headers are attached to every response.
    Exceeded limits return 429 with a ``Retry-After`` header.

    Must be registered **after** the auth state injection middleware so
    that ``request.state.user`` is populated.
    """

    async def dispatch(self, request: Request, call_next):
        # Skip infrastructure endpoints
        path = request.url.path
        if path.startswith(_SKIP_PREFIXES):
            return await call_next(request)

        # Read user context (set by auth middleware)
        user_ctx = getattr(request.state, "user", None) or {}
        role = user_ctx.get("role", "anonymous")
        role_str = role.value if hasattr(role, "value") else str(role)

        # Build identifier: user name for authenticated, IP for anonymous
        if user_ctx.get("authenticated"):
            identifier = user_ctx.get("user", "unknown")
        else:
            host = request.client.host if request.client else "unknown"
            identifier = f"ip:{host}"

        limiter = get_rate_limiter()
        allowed, headers = await limiter.check(identifier, role_str)

        if not allowed:
            return JSONResponse(
                status_code=429,
                content={
                    "detail": f"Rate limit exceeded ({headers.get('X-RateLimit-Limit', '?')}/min). "
                    f"Retry after {headers.get('Retry-After', '60')}s.",
                },
                headers=headers,
            )

        response = await call_next(request)

        # Attach rate limit headers to every response
        for k, v in headers.items():
            response.headers[k] = v

        return response

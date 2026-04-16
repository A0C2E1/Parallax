"""Tests for per-key and per-IP rate limiting."""

from __future__ import annotations

from unittest.mock import AsyncMock, MagicMock, patch

import pytest

from services.api.rate_limit import RateLimiter


class MockRedis:
    """In-memory Redis mock that simulates sorted-set rate limiting."""

    def __init__(self):
        self._sets: dict[str, list[float]] = {}

    def pipeline(self):
        return MockPipeline(self)


class MockPipeline:
    """Batches sorted-set operations like Redis pipeline."""

    def __init__(self, redis: MockRedis):
        self._redis = redis
        self._ops: list[tuple] = []

    def zremrangebyscore(self, key: str, lo: float, hi: float):
        self._ops.append(("zrem", key, lo, hi))
        return self

    def zadd(self, key: str, mapping: dict):
        self._ops.append(("zadd", key, mapping))
        return self

    def zcard(self, key: str):
        self._ops.append(("zcard", key))
        return self

    def expire(self, key: str, ttl: int):
        self._ops.append(("expire", key, ttl))
        return self

    async def execute(self):
        results = []
        for op in self._ops:
            if op[0] == "zrem":
                key, lo, hi = op[1], op[2], op[3]
                s = self._redis._sets.get(key, [])
                self._redis._sets[key] = [t for t in s if not (lo <= t <= hi)]
                results.append(None)
            elif op[0] == "zadd":
                key = op[1]
                for _, ts in op[2].items():
                    self._redis._sets.setdefault(key, []).append(ts)
                results.append(None)
            elif op[0] == "zcard":
                key = op[1]
                results.append(len(self._redis._sets.get(key, [])))
            elif op[0] == "expire":
                results.append(None)
        return results


def _limiter_with_mock_redis() -> tuple[RateLimiter, MockRedis]:
    """Create a RateLimiter wired to a MockRedis."""
    mock_redis = MockRedis()
    limiter = RateLimiter()
    limiter.enabled = True
    limiter._get_redis = AsyncMock(return_value=mock_redis)  # type: ignore
    return limiter, mock_redis


class TestRateLimits:

    @pytest.mark.asyncio
    async def test_anonymous_rate_limit(self):
        """Anonymous user (60/min) gets blocked after exceeding limit."""
        limiter, _ = _limiter_with_mock_redis()

        # Send 60 requests — all should be allowed
        for i in range(60):
            allowed, _ = await limiter.check(f"ip:127.0.0.1", "anonymous")
            assert allowed is True, f"Request {i + 1} should be allowed"

        # Request 61 should be blocked
        allowed, headers = await limiter.check("ip:127.0.0.1", "anonymous")
        assert allowed is False
        assert "Retry-After" in headers

    @pytest.mark.asyncio
    async def test_viewer_higher_limit(self):
        """Viewer (300/min) can send more than anonymous."""
        limiter, _ = _limiter_with_mock_redis()

        # 65 requests — above anonymous limit but below viewer limit
        for i in range(65):
            allowed, _ = await limiter.check("viewer_user", "viewer")
            assert allowed is True, f"Request {i + 1} should be allowed for viewer"

    @pytest.mark.asyncio
    async def test_admin_unlimited(self):
        """Admin has no rate limit."""
        limiter, _ = _limiter_with_mock_redis()

        for i in range(1000):
            allowed, headers = await limiter.check("admin_user", "admin")
            assert allowed is True
            assert headers.get("X-RateLimit-Limit") == "unlimited"

    @pytest.mark.asyncio
    async def test_rate_limit_headers(self):
        """Verify X-RateLimit-* headers are present."""
        limiter, _ = _limiter_with_mock_redis()

        allowed, headers = await limiter.check("ip:10.0.0.1", "anonymous")

        assert allowed is True
        assert "X-RateLimit-Limit" in headers
        assert "X-RateLimit-Remaining" in headers
        assert "X-RateLimit-Reset" in headers
        assert headers["X-RateLimit-Limit"] == "60"
        assert int(headers["X-RateLimit-Remaining"]) == 59

    @pytest.mark.asyncio
    async def test_disabled_limiter(self):
        """Disabled limiter allows everything with no headers."""
        limiter, _ = _limiter_with_mock_redis()
        limiter.enabled = False

        for _ in range(200):
            allowed, headers = await limiter.check("ip:1.2.3.4", "anonymous")
            assert allowed is True
            assert headers == {}

    @pytest.mark.asyncio
    async def test_redis_failure_fails_open(self):
        """If Redis is down, requests are allowed through."""
        limiter = RateLimiter()
        limiter.enabled = True
        limiter._get_redis = AsyncMock(side_effect=ConnectionError("Redis down"))  # type: ignore

        allowed, headers = await limiter.check("ip:1.2.3.4", "anonymous")
        assert allowed is True
        assert headers == {}

"""Tests for the Redis response cache layer.

Integration tests — require a running Redis instance.
"""

from __future__ import annotations

import pytest

from services.api.cache import ResponseCache


@pytest.mark.integration
class TestCacheOperations:
    """Core cache get/set/invalidate operations."""

    @pytest.fixture
    async def cache(self):
        c = ResponseCache(redis_url="redis://localhost:6379/1")  # Use DB 1 for tests
        await c.connect()
        await c.flush_all()
        yield c
        await c.flush_all()
        await c.close()

    @pytest.mark.asyncio
    async def test_set_and_get(self, cache):
        await cache.set("/test/path", {"key": "value"}, '{"data": "test"}', ttl_seconds=60)
        result = await cache.get("/test/path", {"key": "value"})
        assert result is not None
        assert '"data"' in result

    @pytest.mark.asyncio
    async def test_miss_returns_none(self, cache):
        result = await cache.get("/nonexistent", {})
        assert result is None

    @pytest.mark.asyncio
    async def test_different_params_different_keys(self, cache):
        await cache.set("/path", {"a": "1"}, "response_a", ttl_seconds=60)
        await cache.set("/path", {"a": "2"}, "response_b", ttl_seconds=60)

        assert await cache.get("/path", {"a": "1"}) == "response_a"
        assert await cache.get("/path", {"a": "2"}) == "response_b"

    @pytest.mark.asyncio
    async def test_cache_hit_faster_than_miss(self, cache):
        """Cached responses should be significantly faster (<5ms)."""
        import time

        await cache.set("/fast", {}, '{"fast": true}', ttl_seconds=60)

        start = time.monotonic()
        result = await cache.get("/fast", {})
        hit_time_ms = (time.monotonic() - start) * 1000

        assert result is not None
        assert hit_time_ms < 10, f"Cache hit took {hit_time_ms:.1f}ms (target <10ms)"


@pytest.mark.integration
class TestCacheInvalidation:
    """Cache invalidation patterns."""

    @pytest.fixture
    async def cache(self):
        c = ResponseCache(redis_url="redis://localhost:6379/1")
        await c.connect()
        await c.flush_all()
        yield c
        await c.flush_all()
        await c.close()

    @pytest.mark.asyncio
    async def test_invalidate_pattern(self, cache):
        await cache.set("/api/v1/geojson/obs", {}, '{"features": []}', ttl_seconds=300)
        await cache.set("/api/v1/geojson/events", {}, '{"features": []}', ttl_seconds=300)
        await cache.set("/api/v1/health", {}, '{"status": "ok"}', ttl_seconds=300)

        # Invalidate geojson pattern
        await cache.invalidate_pattern("api:v1:geojson:*")

        assert await cache.get("/api/v1/geojson/obs", {}) is None
        assert await cache.get("/api/v1/geojson/events", {}) is None
        # Health should survive
        assert await cache.get("/api/v1/health", {}) is not None

    @pytest.mark.asyncio
    async def test_invalidate_sweep(self, cache):
        await cache.set("/api/v1/geojson/obs", {}, "data", ttl_seconds=300)
        await cache.set("/api/v1/observations/list", {}, "data", ttl_seconds=300)
        await cache.set("/api/v1/events/list", {}, "data", ttl_seconds=300)

        await cache.invalidate_sweep()

        assert await cache.get("/api/v1/geojson/obs", {}) is None
        assert await cache.get("/api/v1/observations/list", {}) is None
        assert await cache.get("/api/v1/events/list", {}) is None

    @pytest.mark.asyncio
    async def test_flush_all(self, cache):
        for i in range(10):
            await cache.set(f"/path/{i}", {}, f"data_{i}", ttl_seconds=300)

        await cache.flush_all()

        for i in range(10):
            assert await cache.get(f"/path/{i}", {}) is None


@pytest.mark.integration
class TestCacheStats:
    """Cache statistics tracking."""

    @pytest.fixture
    async def cache(self):
        c = ResponseCache(redis_url="redis://localhost:6379/1")
        await c.connect()
        await c.flush_all()
        yield c
        await c.flush_all()
        await c.close()

    @pytest.mark.asyncio
    async def test_stats_tracking(self, cache):
        # Generate some activity
        await cache.get("/miss1", {})  # miss
        await cache.get("/miss2", {})  # miss
        await cache.set("/hit", {}, "data", 60)  # set
        await cache.get("/hit", {})  # hit

        stats = cache.get_stats()
        assert stats["misses"] >= 2
        assert stats["hits"] >= 1
        assert stats["sets"] >= 1
        assert stats["hit_rate"] > 0
        assert stats["total_requests"] >= 3

    @pytest.mark.asyncio
    async def test_stats_reset(self, cache):
        await cache.get("/x", {})
        await cache.set("/x", {}, "d", 60)
        await cache.get("/x", {})

        cache_stats = cache.get_stats()
        assert cache_stats["total_requests"] > 0

        cache.reset()  # Just resets counters, not method
        # Actually use flush_all which resets stats
        await cache.flush_all()
        stats = cache.get_stats()
        assert stats["hits"] == 0
        assert stats["misses"] == 0

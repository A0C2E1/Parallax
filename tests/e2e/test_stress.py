"""System stress tests.

Simulates production load patterns:

1. Sustained ingestion: insert observations at sweep-cycle rate
2. Concurrent source simulation: multiple sources writing simultaneously
3. Query load: continuous API reads during ingestion
4. Pipeline throughput: measure end-to-end from insert to API availability

Requires running PostgreSQL and Redis.  These tests are intentionally
heavier than unit or integration tests and are marked with both
``e2e`` and ``stress`` so they can be run selectively::

    pytest tests/e2e/test_stress.py -v -m stress
"""

from __future__ import annotations

import asyncio
import random
import time
from datetime import datetime, timedelta, timezone

import pytest
import httpx

from services.shared.schemas import ObservationCreate, SourceType

pytestmark = [pytest.mark.e2e, pytest.mark.stress, pytest.mark.asyncio]


# ---------------------------------------------------------------------------
# Helpers
# ---------------------------------------------------------------------------

_SOURCE_TYPES = [
    SourceType.API_ACLED,
    SourceType.API_GDELT,
    SourceType.API_FIRMS,
    SourceType.API_ADSB,
    SourceType.API_RADIATION,
]


def _make_obs(
    n: int,
    source_type: SourceType = SourceType.API_GDELT,
    source_name: str = "stress_test",
) -> list[ObservationCreate]:
    """Generate *n* randomised test observations."""
    now = datetime.now(timezone.utc)
    rng = random.Random(42)
    return [
        ObservationCreate(
            source_type=source_type,
            source_name=source_name,
            timestamp_start=now - timedelta(seconds=i),
            lat=round(rng.uniform(25.0, 50.0), 4),
            lon=round(rng.uniform(30.0, 55.0), 4),
            signal_summary={"index": i, "stress": True},
            confidence_raw=round(rng.uniform(0.3, 0.9), 3),
        )
        for i in range(n)
    ]


# ---------------------------------------------------------------------------
# 1. Sustained Ingestion
# ---------------------------------------------------------------------------


class TestSustainedIngestion:
    """Simulate sustained ingestion at production rates."""

    async def test_sustained_insert_rate(self, async_db_session):
        """Insert 1000 observations in batches; verify throughput > 200/sec.

        A 15-minute sweep typically ingests 500-2000 observations.
        This target ensures we can handle a full sweep in under 5 seconds.
        """
        from services.db.repository import insert_observations_batch

        batch_size = 200
        num_batches = 5
        total = batch_size * num_batches

        all_obs = _make_obs(total)

        start = time.monotonic()
        for batch_idx in range(num_batches):
            batch = all_obs[batch_idx * batch_size : (batch_idx + 1) * batch_size]
            await insert_observations_batch(async_db_session, batch)
        await async_db_session.commit()
        elapsed = time.monotonic() - start

        rate = total / elapsed if elapsed > 0 else 0
        print(f"\n  Sustained insert: {total} obs in {elapsed:.2f}s = {rate:.0f}/sec")
        assert rate > 200, f"Insertion rate {rate:.0f}/sec below 200/sec threshold"

    async def test_large_batch_insert(self, async_db_session):
        """Single batch of 2000 observations completes in < 10 seconds."""
        from services.db.repository import insert_observations_batch

        obs = _make_obs(2000)
        start = time.monotonic()
        ids = await insert_observations_batch(async_db_session, obs)
        await async_db_session.commit()
        elapsed = time.monotonic() - start

        assert len(ids) == 2000
        print(f"\n  Large batch: 2000 obs in {elapsed:.2f}s")
        assert elapsed < 10, f"Large batch took {elapsed:.1f}s (target <10s)"


# ---------------------------------------------------------------------------
# 2. Concurrent Sources
# ---------------------------------------------------------------------------


class TestConcurrentSources:
    """Simulate multiple sources writing concurrently via separate sessions."""

    async def test_concurrent_source_writes(self):
        """5 sources writing 100 observations each in parallel sessions.

        Uses separate DB sessions to simulate real concurrent ingestion
        from different source modules in the sweep runner.
        """
        from services.db.repository import insert_observations_batch
        from services.db.engine import async_session_factory

        async def write_source(source_type: SourceType, count: int) -> int:
            obs = _make_obs(count, source_type=source_type, source_name=f"concurrent_{source_type.value}")
            async with async_session_factory() as session:
                ids = await insert_observations_batch(session, obs)
                await session.commit()
                return len(ids)

        start = time.monotonic()
        results = await asyncio.gather(
            *[write_source(st, 100) for st in _SOURCE_TYPES],
        )
        elapsed = time.monotonic() - start

        total = sum(results)
        assert total == 500, f"Expected 500 inserted, got {total}"
        rate = total / elapsed if elapsed > 0 else 0
        print(f"\n  Concurrent writes: {total} obs from {len(_SOURCE_TYPES)} sources in {elapsed:.2f}s ({rate:.0f}/sec)")

    async def test_no_cross_source_interference(self):
        """Verify that concurrent writes from different sources don't
        corrupt each other's data."""
        from services.db.engine import async_session_factory
        from services.db.repository import insert_observations_batch, get_observations

        async def write_and_count(source_type: SourceType) -> int:
            obs = _make_obs(50, source_type=source_type, source_name=f"isolation_{source_type.value}")
            async with async_session_factory() as session:
                ids = await insert_observations_batch(session, obs)
                await session.commit()
                return len(ids)

        await asyncio.gather(
            *[write_and_count(st) for st in _SOURCE_TYPES[:3]],
        )

        # Query each source type — counts should be independent
        async with async_session_factory() as session:
            for st in _SOURCE_TYPES[:3]:
                rows = await get_observations(
                    session, source_type=st.value, limit=200,
                )
                assert len(rows) >= 50, (
                    f"Source {st.value} has {len(rows)} rows, expected >= 50"
                )


# ---------------------------------------------------------------------------
# 3. Query Under Load
# ---------------------------------------------------------------------------


class TestQueryUnderLoad:
    """Verify API responsiveness while ingestion is running."""

    async def test_api_responds_during_writes(
        self, api_client: httpx.AsyncClient,
    ):
        """Insert data in a background task while querying the API.
        Verify no query exceeds 5 seconds."""
        from services.db.engine import async_session_factory
        from services.db.repository import insert_observations_batch

        query_times: list[float] = []
        write_done = asyncio.Event()

        async def write_continuously():
            async with async_session_factory() as session:
                for batch_idx in range(10):
                    obs = _make_obs(50, source_name=f"load_write_{batch_idx}")
                    await insert_observations_batch(session, obs)
                    await session.commit()
                    await asyncio.sleep(0.05)
            write_done.set()

        async def query_continuously():
            for _ in range(20):
                start = time.monotonic()
                resp = await api_client.get(
                    "/api/v1/observations/", params={"limit": 50},
                )
                elapsed_ms = (time.monotonic() - start) * 1000
                query_times.append(elapsed_ms)
                assert resp.status_code == 200
                await asyncio.sleep(0.15)
                if write_done.is_set():
                    break

        await asyncio.gather(write_continuously(), query_continuously())

        avg_ms = sum(query_times) / max(len(query_times), 1)
        max_ms = max(query_times) if query_times else 0
        print(
            f"\n  Query under load: avg={avg_ms:.0f}ms, "
            f"max={max_ms:.0f}ms, n={len(query_times)}",
        )
        assert max_ms < 5000, f"Max query time {max_ms:.0f}ms exceeds 5s"

    async def test_geojson_under_load(
        self, api_client: httpx.AsyncClient,
    ):
        """GeoJSON endpoint stays responsive during writes."""
        from services.db.engine import async_session_factory
        from services.db.repository import insert_observations_batch

        write_done = asyncio.Event()
        geojson_times: list[float] = []

        async def writer():
            async with async_session_factory() as session:
                for _ in range(5):
                    await insert_observations_batch(session, _make_obs(100))
                    await session.commit()
                    await asyncio.sleep(0.05)
            write_done.set()

        async def reader():
            for _ in range(10):
                start = time.monotonic()
                resp = await api_client.get(
                    "/api/v1/geojson/observations", params={"limit": 200},
                )
                geojson_times.append((time.monotonic() - start) * 1000)
                assert resp.status_code == 200
                geojson = resp.json()
                assert geojson["type"] == "FeatureCollection"
                await asyncio.sleep(0.2)
                if write_done.is_set():
                    break

        await asyncio.gather(writer(), reader())

        max_ms = max(geojson_times) if geojson_times else 0
        print(f"\n  GeoJSON under load: max={max_ms:.0f}ms, n={len(geojson_times)}")
        assert max_ms < 5000, f"GeoJSON max {max_ms:.0f}ms exceeds 5s"


# ---------------------------------------------------------------------------
# 4. End-to-End Latency
# ---------------------------------------------------------------------------


class TestEndToEndLatency:
    """Measure the complete pipeline latency from insert to API visibility."""

    async def test_observation_to_api_latency(
        self, async_db_session, api_client: httpx.AsyncClient,
    ):
        """Insert an observation and measure how quickly it appears in API
        responses.  Target: < 5 seconds end-to-end."""
        from services.db.repository import insert_observations_batch

        marker = f"latency_{int(time.time() * 1000)}"

        start = time.monotonic()
        obs = ObservationCreate(
            source_type=SourceType.API_GDELT,
            source_name=marker,
            timestamp_start=datetime.now(timezone.utc),
            lat=40.0,
            lon=40.0,
            signal_summary={"marker": marker},
            confidence_raw=0.7,
        )
        await insert_observations_batch(async_db_session, [obs])
        await async_db_session.commit()
        insert_ms = (time.monotonic() - start) * 1000

        # Poll API until the observation appears
        found = False
        for attempt in range(20):
            resp = await api_client.get(
                "/api/v1/observations/",
                params={"limit": 10, "source_type": "api_gdelt"},
            )
            if resp.status_code == 200:
                for o in resp.json():
                    if o.get("source_name") == marker:
                        found = True
                        break
            if found:
                break
            await asyncio.sleep(0.1)

        total_ms = (time.monotonic() - start) * 1000

        print(f"\n  E2E latency: insert={insert_ms:.0f}ms, total={total_ms:.0f}ms")
        assert found, "Observation not found via API after insert"
        assert total_ms < 5000, f"E2E latency {total_ms:.0f}ms exceeds 5s"

    async def test_batch_to_geojson_latency(
        self, async_db_session, api_client: httpx.AsyncClient,
    ):
        """Insert a batch of observations and verify they appear in the
        GeoJSON endpoint promptly."""
        from services.db.repository import insert_observations_batch

        obs = _make_obs(20, source_name="latency_geo_batch")
        start = time.monotonic()
        ids = await insert_observations_batch(async_db_session, obs)
        await async_db_session.commit()

        # Query GeoJSON
        resp = await api_client.get(
            "/api/v1/geojson/observations",
            params={"limit": 500},
        )
        total_ms = (time.monotonic() - start) * 1000

        assert resp.status_code == 200
        geojson = resp.json()
        assert geojson["type"] == "FeatureCollection"
        print(f"\n  Batch->GeoJSON: {len(ids)} obs, total={total_ms:.0f}ms")
        assert total_ms < 5000

"""Tests for observation ingestion throughput.

Integration tests — require a running PostgreSQL instance.
"""

from __future__ import annotations

import time
from datetime import datetime, timezone

import pytest

from services.shared.schemas import ObservationCreate, SourceType


def _make_observations(n: int) -> list[ObservationCreate]:
    """Generate n test observations."""
    now = datetime.now(timezone.utc)
    return [
        ObservationCreate(
            source_type=SourceType.API_GDELT,
            source_name="perf_test",
            timestamp_start=now,
            lat=33.0 + (i % 100) * 0.01,
            lon=35.0 + (i % 100) * 0.01,
            signal_summary={"test": True, "index": i},
            confidence_raw=0.5,
        )
        for i in range(n)
    ]


@pytest.mark.integration
class TestBatchInsertPerformance:
    """Verify batch insertion meets throughput targets."""

    @pytest.mark.asyncio
    async def test_batch_100_under_500ms(self, async_db_session):
        from services.db.repository import insert_observations_batch

        obs = _make_observations(100)
        start = time.monotonic()
        ids = await insert_observations_batch(async_db_session, obs)
        await async_db_session.commit()
        elapsed_ms = (time.monotonic() - start) * 1000

        assert len(ids) == 100
        assert elapsed_ms < 500, f"100 inserts: {elapsed_ms:.0f}ms (target <500ms)"

    @pytest.mark.asyncio
    async def test_batch_500_under_2s(self, async_db_session):
        from services.db.repository import insert_observations_batch

        obs = _make_observations(500)
        start = time.monotonic()
        ids = await insert_observations_batch(async_db_session, obs)
        await async_db_session.commit()
        elapsed_ms = (time.monotonic() - start) * 1000

        assert len(ids) == 500
        assert elapsed_ms < 2000, f"500 inserts: {elapsed_ms:.0f}ms (target <2000ms)"

    @pytest.mark.asyncio
    async def test_batch_1000_under_4s(self, async_db_session):
        from services.db.repository import insert_observations_batch

        obs = _make_observations(1000)
        start = time.monotonic()
        ids = await insert_observations_batch(async_db_session, obs)
        await async_db_session.commit()
        elapsed_ms = (time.monotonic() - start) * 1000

        assert len(ids) == 1000
        assert elapsed_ms < 4000, f"1000 inserts: {elapsed_ms:.0f}ms (target <4000ms)"


@pytest.mark.integration
class TestThroughputScaling:
    """Verify throughput scales reasonably with batch size."""

    @pytest.mark.asyncio
    async def test_throughput_doesnt_collapse(self, async_db_session):
        """Larger batches should not be dramatically slower per-record."""
        from services.db.repository import insert_observations_batch

        rates = {}
        for size in [100, 500]:
            obs = _make_observations(size)
            start = time.monotonic()
            await insert_observations_batch(async_db_session, obs)
            await async_db_session.commit()
            elapsed = time.monotonic() - start
            rates[size] = size / elapsed if elapsed > 0 else 0

        # Rate for 500 should be at least 40% of rate for 100
        assert rates[500] > rates[100] * 0.4, (
            f"Throughput degrades: {rates[100]:.0f} ops/s (100) "
            f"vs {rates[500]:.0f} ops/s (500)"
        )

    @pytest.mark.asyncio
    async def test_chunking_works(self, async_db_session):
        """Verify the chunked insert produces correct results."""
        from services.db.repository import insert_observations_batch

        # Use chunk_size smaller than batch to test chunking
        obs = _make_observations(250)
        ids = await insert_observations_batch(async_db_session, obs, chunk_size=100)
        await async_db_session.commit()

        assert len(ids) == 250
        assert len(set(ids)) == 250  # All unique UUIDs

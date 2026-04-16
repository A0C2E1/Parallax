"""Tests verifying database performance indexes exist and are used by the query planner.

These are integration tests — they require a running PostgreSQL instance
with migrations applied (including 003_performance_indexes).
"""

from __future__ import annotations

import json
import time

import pytest
from sqlalchemy import text


@pytest.mark.integration
class TestObservationIndexes:
    """Verify observation table indexes exist and are used."""

    @pytest.mark.asyncio
    async def test_observation_indexes_exist(self, async_db_session):
        """Verify all performance indexes on the observations table."""
        result = await async_db_session.execute(
            text(
                "SELECT indexname FROM pg_indexes "
                "WHERE tablename = 'observations' ORDER BY indexname"
            )
        )
        indexes = {row[0] for row in result}

        expected = [
            "idx_obs_source_time_covering",
            "idx_obs_timestamp_desc",
            "idx_obs_sweep",
            "idx_obs_recent",
            "idx_obs_ingested",
        ]
        for idx in expected:
            assert idx in indexes, f"Missing index: {idx}"

    @pytest.mark.asyncio
    async def test_source_time_query_uses_index(self, async_db_session):
        """Verify source_type + time range query uses the covering index."""
        result = await async_db_session.execute(
            text(
                "EXPLAIN (FORMAT JSON) "
                "SELECT * FROM observations "
                "WHERE source_type = 'api_acled' "
                "AND timestamp_start > NOW() - INTERVAL '7 days' "
                "ORDER BY timestamp_start DESC LIMIT 100"
            )
        )
        plan = result.fetchone()[0]
        plan_str = json.dumps(plan)
        # Should use an index scan, not a sequential scan on large tables
        assert "Index" in plan_str or "Bitmap" in plan_str, (
            f"Query not using index. Plan: {plan_str[:500]}"
        )

    @pytest.mark.asyncio
    async def test_sweep_query_uses_partial_index(self, async_db_session):
        """Verify sweep_id queries use the partial index."""
        result = await async_db_session.execute(
            text(
                "EXPLAIN (FORMAT JSON) "
                "SELECT source_type, count(*) FROM observations "
                "WHERE sweep_id = 'test-sweep-123' "
                "GROUP BY source_type"
            )
        )
        plan = result.fetchone()[0]
        plan_str = json.dumps(plan)
        assert "Index" in plan_str or "Bitmap" in plan_str


@pytest.mark.integration
class TestEventIndexes:
    """Verify candidate_events table indexes."""

    @pytest.mark.asyncio
    async def test_event_indexes_exist(self, async_db_session):
        result = await async_db_session.execute(
            text(
                "SELECT indexname FROM pg_indexes "
                "WHERE tablename = 'candidate_events' ORDER BY indexname"
            )
        )
        indexes = {row[0] for row in result}

        expected = [
            "idx_events_tier_status_time",
            "idx_events_confidence",
            "idx_events_review_queue",
            "idx_events_model_version",
        ]
        for idx in expected:
            assert idx in indexes, f"Missing index: {idx}"

    @pytest.mark.asyncio
    async def test_alert_feed_query_uses_index(self, async_db_session):
        """The most common events query: filter by tier + status, ordered by time."""
        result = await async_db_session.execute(
            text(
                "EXPLAIN (FORMAT JSON) "
                "SELECT * FROM candidate_events "
                "WHERE alert_tier = 'flash' AND status = 'tentative' "
                "ORDER BY time_window_start DESC LIMIT 50"
            )
        )
        plan = result.fetchone()[0]
        plan_str = json.dumps(plan)
        assert "Index" in plan_str or "Bitmap" in plan_str


@pytest.mark.integration
class TestHistoricalIndexes:
    """Verify historical_reference_events indexes."""

    @pytest.mark.asyncio
    async def test_historical_indexes_exist(self, async_db_session):
        result = await async_db_session.execute(
            text(
                "SELECT indexname FROM pg_indexes "
                "WHERE tablename = 'historical_reference_events' ORDER BY indexname"
            )
        )
        indexes = {row[0] for row in result}

        assert "idx_hist_time_class" in indexes
        assert "idx_hist_provenance" in indexes


@pytest.mark.integration
class TestGeoJSONQueryPerformance:
    """Verify GeoJSON server-side generation meets performance targets."""

    @pytest.mark.asyncio
    async def test_geojson_under_2s(self, async_db_session):
        """GeoJSON generation for 2000 features should complete in <2 seconds."""
        from services.db.repository import get_observations_geojson

        start = time.monotonic()
        result = await get_observations_geojson(async_db_session, limit=2000)
        elapsed_ms = (time.monotonic() - start) * 1000

        assert result["type"] == "FeatureCollection"
        assert elapsed_ms < 2000, (
            f"GeoJSON query too slow: {elapsed_ms:.0f}ms (target <2000ms)"
        )

    @pytest.mark.asyncio
    async def test_geojson_with_filters_under_1s(self, async_db_session):
        """Filtered GeoJSON should be faster than unfiltered."""
        from services.db.repository import get_observations_geojson

        start = time.monotonic()
        result = await get_observations_geojson(
            async_db_session,
            source_types=["api_acled"],
            bbox=(30.0, 25.0, 55.0, 42.0),
            limit=500,
        )
        elapsed_ms = (time.monotonic() - start) * 1000

        assert result["type"] == "FeatureCollection"
        assert elapsed_ms < 1000

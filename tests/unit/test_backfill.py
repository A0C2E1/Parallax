"""Tests for the data gap detection and backfill system."""

from __future__ import annotations

from datetime import datetime, timezone, timedelta

import pytest

from services.sources.backfill import BackfillManager, DataGap, BACKFILLABLE_SOURCES, REALTIME_ONLY_SOURCES


@pytest.fixture
def manager():
    return BackfillManager(expected_interval_seconds=900)  # 15 min


class TestGapDetection:
    def test_gap_detected(self, manager):
        t1 = datetime.now(timezone.utc) - timedelta(hours=3)
        t2 = datetime.now(timezone.utc)

        manager.check_for_gaps("api_acled", t1)
        manager.check_for_gaps("api_acled", t2)

        assert len(manager._gaps) == 1
        gap = manager._gaps[0]
        assert gap.source_type == "api_acled"
        assert gap.duration_hours > 2.5

    def test_no_gap_normal_interval(self, manager):
        now = datetime.now(timezone.utc)
        t1 = now - timedelta(minutes=15)
        t2 = now

        manager.check_for_gaps("api_acled", t1)
        manager.check_for_gaps("api_acled", t2)

        assert len(manager._gaps) == 0

    def test_first_observation_no_gap(self, manager):
        manager.check_for_gaps("api_acled", datetime.now(timezone.utc))
        assert len(manager._gaps) == 0

    def test_multiple_sources_independent(self, manager):
        old = datetime.now(timezone.utc) - timedelta(hours=2)
        now = datetime.now(timezone.utc)

        manager.check_for_gaps("api_acled", old)
        manager.check_for_gaps("api_gdelt", old)
        manager.check_for_gaps("api_acled", now)
        # Only ACLED should have a gap
        assert len(manager._gaps) == 1
        assert manager._gaps[0].source_type == "api_acled"


class TestBackfillEligibility:
    def test_backfillable_in_pending(self, manager):
        old = datetime.now(timezone.utc) - timedelta(hours=2)
        now = datetime.now(timezone.utc)

        manager.check_for_gaps("api_acled", old)
        manager.check_for_gaps("api_acled", now)

        pending = manager.get_pending_backfills()
        assert len(pending) == 1
        assert pending[0].source_type == "api_acled"

    def test_realtime_not_in_pending(self, manager):
        old = datetime.now(timezone.utc) - timedelta(hours=2)
        now = datetime.now(timezone.utc)

        manager.check_for_gaps("wifi_csi", old)
        manager.check_for_gaps("wifi_csi", now)

        # Gap detected but not pending backfill (real-time only)
        assert len(manager._gaps) == 1
        pending = manager.get_pending_backfills()
        assert len(pending) == 0

    def test_already_attempted_not_pending(self, manager):
        old = datetime.now(timezone.utc) - timedelta(hours=2)
        now = datetime.now(timezone.utc)

        manager.check_for_gaps("api_firms", old)
        manager.check_for_gaps("api_firms", now)

        manager._gaps[0].recovery_attempted = True
        pending = manager.get_pending_backfills()
        assert len(pending) == 0


class TestBackfillExecution:
    @pytest.mark.asyncio
    async def test_successful_backfill(self, manager):
        gap = DataGap(
            source_type="api_acled",
            gap_start=datetime.now(timezone.utc) - timedelta(hours=2),
            gap_end=datetime.now(timezone.utc),
            expected_observations=8,
        )
        manager._gaps.append(gap)

        # Mock source module
        class MockSource:
            config = {}
            async def fetch(self):
                class Obs:
                    pass
                return [Obs() for _ in range(5)]
            async def close(self):
                pass

        count = await manager.execute_backfill(gap, MockSource())
        assert count == 5
        assert gap.recovered
        assert gap.actual_observations == 5

    @pytest.mark.asyncio
    async def test_failed_backfill(self, manager):
        gap = DataGap(
            source_type="api_acled",
            gap_start=datetime.now(timezone.utc) - timedelta(hours=1),
            gap_end=datetime.now(timezone.utc),
            expected_observations=4,
        )
        manager._gaps.append(gap)

        class FailingSource:
            config = {}
            async def fetch(self):
                raise ConnectionError("API down")
            async def close(self):
                pass

        count = await manager.execute_backfill(gap, FailingSource())
        assert count == 0
        assert not gap.recovered
        assert gap.recovery_attempted


class TestGapSummary:
    def test_summary_counts(self, manager):
        now = datetime.now(timezone.utc)

        # Create 3 gaps
        for src in ["api_acled", "api_gdelt", "wifi_csi"]:
            old = now - timedelta(hours=2)
            manager.check_for_gaps(src, old)
            manager.check_for_gaps(src, now)

        summary = manager.get_gap_summary()
        assert summary["total_gaps"] == 3
        assert summary["pending_backfills"] == 2  # acled + gdelt (wifi_csi is realtime)
        assert summary["unrecoverable"] == 1  # wifi_csi
        assert summary["total_gap_hours"] > 5
        assert "api_acled" in summary["gaps_by_source"]


class TestDataGapProperties:
    def test_duration(self):
        gap = DataGap(
            source_type="test",
            gap_start=datetime(2024, 1, 1, 0, 0, tzinfo=timezone.utc),
            gap_end=datetime(2024, 1, 1, 6, 0, tzinfo=timezone.utc),
            expected_observations=24,
        )
        assert gap.duration == timedelta(hours=6)
        assert gap.duration_hours == 6.0


class TestSourceClassification:
    def test_backfillable_sources(self):
        assert "api_acled" in BACKFILLABLE_SOURCES
        assert "api_firms" in BACKFILLABLE_SOURCES
        assert "iss_ephemeris" in BACKFILLABLE_SOURCES

    def test_realtime_sources(self):
        assert "wifi_csi" in REALTIME_ONLY_SOURCES
        assert "rf_flipper" in REALTIME_ONLY_SOURCES
        assert "api_adsb" in REALTIME_ONLY_SOURCES

    def test_no_overlap(self):
        assert BACKFILLABLE_SOURCES.isdisjoint(REALTIME_ONLY_SOURCES)

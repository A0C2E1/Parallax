"""Tests for the ReplayArchiveBuilder."""

from __future__ import annotations

from datetime import datetime, timezone
from unittest.mock import AsyncMock, MagicMock, patch
from uuid import uuid4

import pytest

from services.archival.replay_archive import ReplayArchiveBuilder
from tests.fixtures.ipfs_mocks import MockIPFSClient


# ---------------------------------------------------------------------------
# Fake ORM rows
# ---------------------------------------------------------------------------

class FakeObs:
    def __init__(self, i: int):
        self.observation_id = uuid4()
        self.source_type = "api_acled"
        self.source_name = "acled"
        self.timestamp_start = datetime(2024, 6, 15, i, 0, tzinfo=timezone.utc)
        self.timestamp_end = None
        self.lat = 50.0 + i * 0.01
        self.lon = 30.0
        self.altitude_m = None
        self.signal_summary = {"event_type": "Battles"}
        self.confidence_raw = 0.8
        self.sweep_id = "sweep-test"
        self._sa_instance_state = "x"


class FakeEvent:
    def __init__(self):
        self.event_id = uuid4()
        self.event_type_candidate = "correlation"
        self.alert_tier = "priority"
        self.time_window_start = datetime(2024, 6, 15, 0, tzinfo=timezone.utc)
        self.time_window_end = datetime(2024, 6, 15, 12, tzinfo=timezone.utc)
        self.lat = 50.05
        self.lon = 30.0
        self.confidence_score = 0.78
        self.source_count = 3
        self.domain_count = 2
        self.explanation_summary = "Test"
        self.model_version = "v0.1"
        self._sa_instance_state = "x"


class FakeHist:
    def __init__(self):
        self.reference_event_id = uuid4()
        self.event_label = "Historical strike"
        self.event_class = "missile_impact"
        self.datetime = datetime(2024, 1, 1, tzinfo=timezone.utc)
        self.lat = 50.0
        self.lon = 30.0
        self.source_provenance = "acled_2024"
        self._sa_instance_state = "x"


# ---------------------------------------------------------------------------
# Tests
# ---------------------------------------------------------------------------


class TestBuildAndPublish:

    @pytest.mark.asyncio
    async def test_build_and_publish(self):
        mock_ipfs = MockIPFSClient()
        rab = ReplayArchiveBuilder(ipfs_client=mock_ipfs)

        with patch("services.db.repository.get_observations", new_callable=AsyncMock, return_value=[FakeObs(i) for i in range(5)]), \
             patch("services.db.repository.get_candidate_events", new_callable=AsyncMock, return_value=[FakeEvent()]), \
             patch("services.db.repository.get_historical_events", new_callable=AsyncMock, return_value=[FakeHist()]):

            result = await rab.build_and_publish(
                session=MagicMock(),
                time_start=datetime(2024, 6, 15, tzinfo=timezone.utc),
                time_end=datetime(2024, 6, 16, tzinfo=timezone.utc),
                description="Test archive",
            )

        assert result["cid"] is not None
        assert result["verified"] is True
        assert result["manifest"]["observation_count"] == 5
        assert result["manifest"]["event_count"] == 1
        assert result["manifest"]["historical_count"] == 1
        assert result["size_kb"] > 0

    @pytest.mark.asyncio
    async def test_build_and_publish_ipfs_down(self):
        mock_ipfs = MockIPFSClient(available=False)
        rab = ReplayArchiveBuilder(ipfs_client=mock_ipfs)

        with patch("services.db.repository.get_observations", new_callable=AsyncMock, return_value=[FakeObs(0)]), \
             patch("services.db.repository.get_candidate_events", new_callable=AsyncMock, return_value=[]), \
             patch("services.db.repository.get_historical_events", new_callable=AsyncMock, return_value=[]):

            result = await rab.build_and_publish(
                session=MagicMock(),
                time_start=datetime(2024, 6, 15, tzinfo=timezone.utc),
                time_end=datetime(2024, 6, 16, tzinfo=timezone.utc),
            )

        assert result["cid"] is None
        assert result["manifest"]["observation_count"] == 1
        assert result["verified"] is False


class TestListArchives:

    @pytest.mark.asyncio
    async def test_list_archives(self):
        mock_ipfs = MockIPFSClient()

        # Seed a replay archive
        from services.archival.bundles import BundleBuilder
        builder = BundleBuilder()
        archive = builder.build_replay_archive(
            observations=[{"observation_id": "x", "source_type": "api_acled",
                           "source_name": "acled", "timestamp_start": "2024-01-01"}],
            events=[],
            historical_events=[],
            time_start="2024-01-01",
            time_end="2024-03-31",
            description="Q1",
        )
        await mock_ipfs.add_json(archive, pin=True)

        rab = ReplayArchiveBuilder(ipfs_client=mock_ipfs)
        archives = await rab.list_archives()

        assert len(archives) == 1
        assert archives[0]["type"] == "replay"
        assert archives[0]["observation_count"] == 1

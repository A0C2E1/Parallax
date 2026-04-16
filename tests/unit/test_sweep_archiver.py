"""Tests for the SweepArchiver (IPFS archival of sweep data)."""

from __future__ import annotations

from uuid import uuid4

import pytest

from services.archival.archiver import SweepArchiver
from tests.fixtures.ipfs_mocks import MockIPFSClient


# ---------------------------------------------------------------------------
# Helpers
# ---------------------------------------------------------------------------

SWEEP = {
    "sweep_id": "sweep-test-001",
    "started_at": "2024-06-15T10:00:00Z",
    "completed_at": "2024-06-15T10:01:30Z",
}


def _obs(n: int = 5) -> list[dict]:
    return [
        {
            "observation_id": str(uuid4()),
            "source_type": "api_acled",
            "source_name": "acled",
            "timestamp_start": f"2024-06-15T{10 + i}:00:00Z",
            "lat": 50.0 + i * 0.01,
            "lon": 30.0,
            "confidence_raw": 0.8,
            "signal_summary": {"event_type": "Battles"},
            "sweep_id": "sweep-test-001",
        }
        for i in range(n)
    ]


def _events(n: int = 1) -> list[dict]:
    return [
        {
            "event_id": str(uuid4()),
            "event_type_candidate": "test",
            "alert_tier": "routine",
            "time_window_start": "2024-06-15T10:00:00Z",
            "time_window_end": "2024-06-15T11:00:00Z",
            "lat": 50.0,
            "lon": 30.0,
            "confidence_score": 0.7,
            "source_count": 2,
            "domain_count": 1,
            "model_version": "v0.1",
        }
        for _ in range(n)
    ]


# ---------------------------------------------------------------------------
# Tests
# ---------------------------------------------------------------------------


class TestArchiveSweep:

    @pytest.mark.asyncio
    async def test_archive_sweep_success(self):
        mock_ipfs = MockIPFSClient()
        archiver = SweepArchiver(ipfs_client=mock_ipfs)

        cid = await archiver.archive_sweep(SWEEP, _obs(5), _events(1))

        assert cid is not None
        assert cid.startswith("bafk")
        assert cid in mock_ipfs.pins
        assert archiver._stats["archived"] == 1

    @pytest.mark.asyncio
    async def test_archive_sweep_ipfs_down(self):
        mock_ipfs = MockIPFSClient(available=False)
        archiver = SweepArchiver(ipfs_client=mock_ipfs)

        cid = await archiver.archive_sweep(SWEEP, _obs(3), _events(1))

        assert cid is None
        # No crash, no failed stat (skipped, not failed)
        assert archiver._stats["archived"] == 0

    @pytest.mark.asyncio
    async def test_verify_after_archive(self):
        mock_ipfs = MockIPFSClient()
        archiver = SweepArchiver(ipfs_client=mock_ipfs)

        cid = await archiver.archive_sweep(SWEEP, _obs(5), _events(1))
        assert cid is not None
        assert archiver._stats["verified"] == 1

    @pytest.mark.asyncio
    async def test_restore_sweep(self):
        mock_ipfs = MockIPFSClient()
        archiver = SweepArchiver(ipfs_client=mock_ipfs)

        cid = await archiver.archive_sweep(SWEEP, _obs(3), [])
        assert cid is not None

        bundle = await archiver.restore_sweep_from_cid(cid)
        assert bundle is not None
        assert bundle["manifest"]["observation_count"] == 3
        assert len(bundle["observations"]) == 3

    @pytest.mark.asyncio
    async def test_restore_invalid_cid(self):
        mock_ipfs = MockIPFSClient()
        archiver = SweepArchiver(ipfs_client=mock_ipfs)

        bundle = await archiver.restore_sweep_from_cid("QmNonexistent")
        assert bundle is None


class TestStats:

    @pytest.mark.asyncio
    async def test_stats(self):
        mock_ipfs = MockIPFSClient()
        archiver = SweepArchiver(ipfs_client=mock_ipfs)

        for i in range(3):
            sweep = {**SWEEP, "sweep_id": f"sweep-{i}"}
            await archiver.archive_sweep(sweep, _obs(2), [])

        stats = archiver.get_stats()
        assert stats["archived"] == 3
        assert stats["verified"] == 3
        assert stats["failed"] == 0
        assert stats["bytes_total"] > 0
        assert stats["bytes_total_mb"] >= 0

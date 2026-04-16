"""Tests for the PinManager (retention, cleanup, GC)."""

from __future__ import annotations

from unittest.mock import AsyncMock, MagicMock

import pytest

from services.archival.pin_manager import PinManager
from tests.fixtures.ipfs_mocks import MockIPFSClient


# ---------------------------------------------------------------------------
# Helpers
# ---------------------------------------------------------------------------

def _mock_session_with_rows(rows: list) -> MagicMock:
    """Create a mock async session that returns the given rows."""
    mock_result = MagicMock()
    mock_result.fetchall.return_value = rows
    mock_session = MagicMock()
    mock_session.execute = AsyncMock(return_value=mock_result)
    return mock_session


class FakeSweepRow:
    """Mimics a SQLAlchemy row from sweep_records."""
    def __init__(self, sweep_id: str, cid: str):
        self.sweep_id = sweep_id
        self.cid = cid


# ---------------------------------------------------------------------------
# Tests
# ---------------------------------------------------------------------------


class TestCleanup:

    @pytest.mark.asyncio
    async def test_cleanup_old_sweeps(self):
        mock_ipfs = MockIPFSClient()
        # Pre-pin 3 CIDs
        mock_ipfs.pins = {"cid_a", "cid_b", "cid_c"}

        pm = PinManager(ipfs_client=mock_ipfs, sweep_retention_days=7)

        session = _mock_session_with_rows([
            FakeSweepRow("sweep-1", "cid_a"),
            FakeSweepRow("sweep-2", "cid_b"),
            FakeSweepRow("sweep-3", "cid_c"),
        ])

        result = await pm.cleanup_expired_sweeps(session)

        assert result["unpinned"] == 3
        assert result["errors"] == 0
        assert "cid_a" not in mock_ipfs.pins
        assert "cid_b" not in mock_ipfs.pins
        assert "cid_c" not in mock_ipfs.pins

    @pytest.mark.asyncio
    async def test_cleanup_retains_recent(self):
        """When DB returns no rows (all within retention), nothing is unpinned."""
        mock_ipfs = MockIPFSClient()
        mock_ipfs.pins = {"cid_recent"}

        pm = PinManager(ipfs_client=mock_ipfs, sweep_retention_days=7)
        session = _mock_session_with_rows([])  # No expired rows

        result = await pm.cleanup_expired_sweeps(session)

        assert result["unpinned"] == 0
        assert "cid_recent" in mock_ipfs.pins

    @pytest.mark.asyncio
    async def test_cleanup_handles_db_error(self):
        mock_ipfs = MockIPFSClient()
        pm = PinManager(ipfs_client=mock_ipfs)

        session = MagicMock()
        session.execute = AsyncMock(side_effect=RuntimeError("DB down"))

        result = await pm.cleanup_expired_sweeps(session)

        assert result["errors"] == 1
        assert result["unpinned"] == 0


class TestStorageUsage:

    @pytest.mark.asyncio
    async def test_storage_usage(self):
        mock_ipfs = MockIPFSClient()
        mock_ipfs.pins = {"a", "b", "c"}

        pm = PinManager(ipfs_client=mock_ipfs, max_storage_gb=50.0)
        usage = await pm.get_storage_usage()

        assert usage["pinned_count"] == 3
        assert usage["budget_mb"] == 50.0 * 1024
        assert isinstance(usage["usage_pct"], float)
        assert isinstance(usage["budget_usage_pct"], float)
        assert usage["repo_size_mb"] >= 0

    @pytest.mark.asyncio
    async def test_storage_usage_ipfs_down(self):
        mock_ipfs = MockIPFSClient(available=False)
        pm = PinManager(ipfs_client=mock_ipfs)
        usage = await pm.get_storage_usage()

        # Should not crash, returns zeros
        assert usage["pinned_count"] == 0


class TestGarbageCollection:

    @pytest.mark.asyncio
    async def test_gc(self):
        mock_ipfs = MockIPFSClient()
        pm = PinManager(ipfs_client=mock_ipfs)

        result = await pm.run_gc()

        assert result["success"] is True
        assert pm._stats["gc_runs"] == 1


class TestStats:

    @pytest.mark.asyncio
    async def test_stats_after_cleanup(self):
        mock_ipfs = MockIPFSClient()
        mock_ipfs.pins = {"cid_1", "cid_2"}

        pm = PinManager(ipfs_client=mock_ipfs)
        session = _mock_session_with_rows([
            FakeSweepRow("s1", "cid_1"),
            FakeSweepRow("s2", "cid_2"),
        ])

        await pm.cleanup_expired_sweeps(session)

        stats = pm.get_stats()
        assert stats["cleanup_runs"] == 1
        assert stats["unpinned"] == 2
        assert stats["errors"] == 0

"""Tests for the SweepOrchestrator — Crucix pattern graceful degradation."""

from __future__ import annotations

from datetime import datetime, timezone

import pytest

from services.shared.schemas import ObservationCreate, SourceType
from services.sources.base import BaseSource
from services.sources.sweep import SweepOrchestrator


# ---------------------------------------------------------------------------
# Test source implementations
# ---------------------------------------------------------------------------

class SuccessSource(BaseSource):
    source_type = SourceType.API_FIRMS
    source_name = "success_source"

    def __init__(self, count: int = 3):
        super().__init__()
        self._count = count

    async def fetch(self) -> list[ObservationCreate]:
        return [
            self._make_observation(
                timestamp_start=datetime.now(timezone.utc),
                lat=50.0 + i,
                lon=30.0 + i,
            )
            for i in range(self._count)
        ]

    async def health_check(self) -> bool:
        return True


class FailingSource(BaseSource):
    source_type = SourceType.API_GDELT
    source_name = "failing_source"

    async def fetch(self) -> list[ObservationCreate]:
        raise RuntimeError("Simulated API failure")

    async def health_check(self) -> bool:
        return False


class SlowSuccessSource(BaseSource):
    source_type = SourceType.API_NOAA
    source_name = "slow_source"

    async def fetch(self) -> list[ObservationCreate]:
        import asyncio
        await asyncio.sleep(0.05)
        return [
            self._make_observation(timestamp_start=datetime.now(timezone.utc))
        ]

    async def health_check(self) -> bool:
        return True


# ---------------------------------------------------------------------------
# Tests
# ---------------------------------------------------------------------------

class TestSweepOrchestrator:
    @pytest.mark.asyncio
    async def test_sweep_empty_sources(self):
        """Sweep with no sources returns empty result — no crash."""
        orch = SweepOrchestrator(sources=[])
        result = await orch.run_sweep()

        assert result.observation_count == 0
        assert result.observations == []
        assert result.sources_queried == []
        assert result.sources_succeeded == []
        assert result.sources_failed == []
        assert result.sweep_id.startswith("sweep-")

    @pytest.mark.asyncio
    async def test_sweep_one_source_success(self):
        """Single successful source returns its observations."""
        orch = SweepOrchestrator(sources=[SuccessSource(count=3)])
        result = await orch.run_sweep()

        assert result.observation_count == 3
        assert len(result.observations) == 3
        assert result.sources_succeeded == ["success_source"]
        assert result.sources_failed == []

    @pytest.mark.asyncio
    async def test_sweep_one_source_failure(self):
        """Single failing source — sweep completes, source is recorded as failed."""
        orch = SweepOrchestrator(sources=[FailingSource()])
        result = await orch.run_sweep()

        assert result.observation_count == 0
        assert result.sources_succeeded == []
        assert result.sources_failed == ["failing_source"]
        assert result.completed_at is not None

    @pytest.mark.asyncio
    async def test_sweep_mixed_results(self):
        """Mix of success and failure — successes are collected, failures logged."""
        orch = SweepOrchestrator(sources=[
            SuccessSource(count=2),
            FailingSource(),
            SlowSuccessSource(),
        ])
        result = await orch.run_sweep()

        assert result.observation_count == 3  # 2 from success + 1 from slow
        assert set(result.sources_succeeded) == {"success_source", "slow_source"}
        assert result.sources_failed == ["failing_source"]

    @pytest.mark.asyncio
    async def test_sweep_id_unique(self):
        """Each sweep generates a unique sweep_id."""
        orch = SweepOrchestrator(sources=[])
        r1 = await orch.run_sweep()
        r2 = await orch.run_sweep()
        assert r1.sweep_id != r2.sweep_id

    @pytest.mark.asyncio
    async def test_sweep_id_injected_into_observations(self):
        """sweep_id is stamped into every observation returned."""
        orch = SweepOrchestrator(sources=[SuccessSource(count=2)])
        result = await orch.run_sweep()

        for obs in result.observations:
            assert obs.sweep_id == result.sweep_id

    def test_register_deregister(self):
        """Sources can be dynamically added and removed."""
        orch = SweepOrchestrator()
        s = SuccessSource()
        orch.register(s)
        assert len(orch.sources) == 1

        removed = orch.deregister("success_source")
        assert removed is s
        assert len(orch.sources) == 0

        assert orch.deregister("nonexistent") is None

"""Integration-style tests for the SweepOrchestrator with mock sources."""

from __future__ import annotations

import asyncio
from datetime import datetime, timezone

import pytest

from services.shared.schemas import ObservationCreate, SourceType
from services.sources.base import BaseSource
from services.sources.sweep import SweepOrchestrator


# ---------------------------------------------------------------------------
# Mock sources
# ---------------------------------------------------------------------------


class FastSuccessSource(BaseSource):
    source_type = SourceType.API_FIRMS
    source_name = "fast_ok"

    async def fetch(self) -> list[ObservationCreate]:
        return [
            self._make_observation(
                timestamp_start=datetime.now(timezone.utc),
                lat=50.0 + i,
                lon=30.0 + i,
                confidence_raw=0.8,
            )
            for i in range(3)
        ]

    async def health_check(self) -> bool:
        return True


class FastSuccessSource2(BaseSource):
    source_type = SourceType.API_NOAA
    source_name = "fast_ok_2"

    async def fetch(self) -> list[ObservationCreate]:
        return [
            self._make_observation(timestamp_start=datetime.now(timezone.utc))
        ]

    async def health_check(self) -> bool:
        return True


class ExplodingSource(BaseSource):
    source_type = SourceType.API_GDELT
    source_name = "boom"

    async def fetch(self) -> list[ObservationCreate]:
        raise RuntimeError("Kaboom!")

    async def health_check(self) -> bool:
        return False


class SlowSource(BaseSource):
    source_type = SourceType.API_ACLED
    source_name = "slowpoke"

    async def fetch(self) -> list[ObservationCreate]:
        await asyncio.sleep(0.5)
        return [
            self._make_observation(timestamp_start=datetime.now(timezone.utc))
        ]

    async def health_check(self) -> bool:
        return True


# ---------------------------------------------------------------------------
# Tests
# ---------------------------------------------------------------------------


class TestSweepWithMockSources:
    @pytest.mark.asyncio
    async def test_mixed_success_and_failure(self):
        orch = SweepOrchestrator(
            sources=[FastSuccessSource(), FastSuccessSource2(), ExplodingSource()]
        )
        result = await orch.run_sweep()

        assert result.observation_count == 4  # 3 + 1
        assert len(result.observations) == 4
        assert set(result.sources_succeeded) == {"fast_ok", "fast_ok_2"}
        assert result.sources_failed == ["boom"]
        assert result.sweep_id.startswith("sweep-")
        assert result.completed_at is not None

    @pytest.mark.asyncio
    async def test_all_observations_have_sweep_id(self):
        orch = SweepOrchestrator(sources=[FastSuccessSource()])
        result = await orch.run_sweep()

        for obs in result.observations:
            assert obs.sweep_id == result.sweep_id

    @pytest.mark.asyncio
    async def test_sweep_result_sources_queried(self):
        orch = SweepOrchestrator(
            sources=[FastSuccessSource(), ExplodingSource()]
        )
        result = await orch.run_sweep()

        assert set(result.sources_queried) == {"fast_ok", "boom"}


class TestSweepTiming:
    @pytest.mark.asyncio
    async def test_concurrent_execution(self):
        """Slow source runs concurrently — total time should be ~0.5s, not 1.5s."""
        orch = SweepOrchestrator(
            sources=[SlowSource(), FastSuccessSource(), FastSuccessSource2()]
        )

        t0 = datetime.now(timezone.utc)
        result = await orch.run_sweep()
        elapsed = (datetime.now(timezone.utc) - t0).total_seconds()

        # All three ran concurrently, so elapsed ≈ slowest source (0.5s)
        assert elapsed < 2.0
        assert result.observation_count == 5  # 1 slow + 3 fast + 1 fast2

    @pytest.mark.asyncio
    async def test_failure_does_not_block(self):
        """A failing source should not delay the sweep."""
        orch = SweepOrchestrator(
            sources=[ExplodingSource(), FastSuccessSource()]
        )

        t0 = datetime.now(timezone.utc)
        result = await orch.run_sweep()
        elapsed = (datetime.now(timezone.utc) - t0).total_seconds()

        assert elapsed < 2.0
        assert result.observation_count == 3

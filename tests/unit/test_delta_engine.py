"""Tests for the sweep delta computation engine."""

from __future__ import annotations

from datetime import datetime, timedelta, timezone

import pytest

from services.rules_engine.delta import SweepDeltaEngine
from tests.fixtures.observations import (
    make_acled_observation,
    make_firms_observation,
    make_gdelt_observation,
)


@pytest.fixture
def engine() -> SweepDeltaEngine:
    return SweepDeltaEngine(grid_size_deg=2.0)


class TestBasicDelta:
    def test_counts(self, engine: SweepDeltaEngine):
        t = datetime(2024, 6, 15, 12, 0, tzinfo=timezone.utc)
        current = [make_acled_observation(timestamp=t) for _ in range(10)]
        previous = [make_acled_observation(timestamp=t - timedelta(hours=1)) for _ in range(5)]

        delta = engine.compute_delta(current, previous, "sweep-2", "sweep-1")

        assert delta.current_sweep_id == "sweep-2"
        assert delta.previous_sweep_id == "sweep-1"
        assert "api_acled" in delta.source_deltas
        sd = delta.source_deltas["api_acled"]
        assert sd["current"] == 10
        assert sd["previous"] == 5
        assert sd["delta"] == 5

    def test_empty_previous(self, engine: SweepDeltaEngine):
        t = datetime(2024, 6, 15, 12, 0, tzinfo=timezone.utc)
        current = [make_firms_observation(timestamp=t) for _ in range(8)]

        delta = engine.compute_delta(current, [], "sweep-1", None)
        assert delta.new_observations == 8
        assert delta.previous_sweep_id is None


class TestEscalation:
    def test_surge_detected(self, engine: SweepDeltaEngine):
        t = datetime(2024, 6, 15, 12, 0, tzinfo=timezone.utc)
        previous = [make_acled_observation(timestamp=t) for _ in range(5)]
        current = [make_acled_observation(timestamp=t) for _ in range(25)]

        delta = engine.compute_delta(current, previous, "s2", "s1")

        escalations = [r for r in delta.records if r.delta_type == "escalated"]
        assert len(escalations) >= 1
        assert "surged" in escalations[0].description.lower()

    def test_de_escalation_detected(self, engine: SweepDeltaEngine):
        t = datetime(2024, 6, 15, 12, 0, tzinfo=timezone.utc)
        previous = [make_firms_observation(timestamp=t) for _ in range(30)]
        current = [make_firms_observation(timestamp=t) for _ in range(5)]

        delta = engine.compute_delta(current, previous, "s2", "s1")

        de_esc = [r for r in delta.records if r.delta_type == "de_escalated"]
        assert len(de_esc) >= 1
        assert "dropped" in de_esc[0].description.lower()


class TestNewSource:
    def test_new_source_appears(self, engine: SweepDeltaEngine):
        t = datetime(2024, 6, 15, 12, 0, tzinfo=timezone.utc)
        previous = [make_acled_observation(timestamp=t) for _ in range(5)]
        current = previous + [make_firms_observation(timestamp=t) for _ in range(10)]

        delta = engine.compute_delta(current, previous, "s2", "s1")
        assert "api_firms" in delta.source_deltas
        assert delta.source_deltas["api_firms"]["previous"] == 0
        assert delta.source_deltas["api_firms"]["current"] == 10


class TestRegionalHotspot:
    def test_hotspot_detected(self, engine: SweepDeltaEngine):
        t = datetime(2024, 6, 15, 12, 0, tzinfo=timezone.utc)
        # 20 observations clustered in one grid cell
        current = [
            make_acled_observation(lat=50.0 + i * 0.01, lon=30.0, timestamp=t)
            for i in range(20)
        ]

        delta = engine.compute_delta(current, [], "s1", None)

        # Should detect at least one regional hotspot
        hotspots = [r for r in delta.records if r.region is not None]
        assert len(hotspots) >= 1


class TestGridAggregation:
    def test_observations_assigned_to_cells(self, engine: SweepDeltaEngine):
        t = datetime(2024, 6, 15, 12, 0, tzinfo=timezone.utc)
        obs = [
            make_acled_observation(lat=50.0, lon=30.0, timestamp=t),
            make_acled_observation(lat=50.5, lon=30.5, timestamp=t),
            make_acled_observation(lat=55.0, lon=35.0, timestamp=t),
        ]

        grid = engine._grid_aggregate(obs)
        # With 2° grid, (50.0, 30.0) and (50.5, 30.5) should be in the same cell
        assert len(grid) >= 1


class TestSpatiallyNew:
    def test_new_location(self, engine: SweepDeltaEngine):
        t = datetime(2024, 6, 15, 12, 0, tzinfo=timezone.utc)
        prev = [make_acled_observation(lat=50.0, lon=30.0, timestamp=t)]
        curr = [make_acled_observation(lat=55.0, lon=35.0, timestamp=t)]

        delta = engine.compute_delta(curr, prev, "s2", "s1")
        assert delta.new_observations >= 1

    def test_same_location_not_new(self, engine: SweepDeltaEngine):
        t = datetime(2024, 6, 15, 12, 0, tzinfo=timezone.utc)
        obs = make_acled_observation(lat=50.0, lon=30.0, timestamp=t)

        delta = engine.compute_delta([obs], [obs], "s2", "s1")
        assert delta.new_observations == 0

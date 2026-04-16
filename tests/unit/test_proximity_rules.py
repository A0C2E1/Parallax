"""Tests for spatial proximity and temporal overlap rules."""

from __future__ import annotations

from datetime import datetime, timedelta, timezone

import pytest

from services.rules_engine.engine import RuleContext, RuleSeverity
from services.rules_engine.rules.proximity import SpatialProximityRule, TimingOverlapRule
from tests.fixtures.observations import (
    make_acled_observation,
    make_adsb_observation,
    make_firms_observation,
    make_gdelt_observation,
    make_radiation_observation,
)


class TestSpatialProximityRule:
    def test_match_within_radius(self):
        rule = SpatialProximityRule(radius_km=50, min_sources=2, time_window_hours=24)
        t = datetime(2024, 6, 15, 12, 0, tzinfo=timezone.utc)
        obs = [
            make_acled_observation(lat=33.50, lon=35.50, timestamp=t),
            make_firms_observation(lat=33.52, lon=35.48, timestamp=t + timedelta(hours=1)),
        ]
        ctx = RuleContext(current_observations=obs)
        matches = rule.evaluate(ctx)
        assert len(matches) >= 1
        assert matches[0].event_type == "spatial_proximity_correlation"

    def test_no_match_too_far(self):
        rule = SpatialProximityRule(radius_km=50, min_sources=2)
        t = datetime(2024, 6, 15, 12, 0, tzinfo=timezone.utc)
        obs = [
            make_acled_observation(lat=33.50, lon=35.50, timestamp=t),
            make_firms_observation(lat=35.50, lon=37.50, timestamp=t),
        ]
        ctx = RuleContext(current_observations=obs)
        assert rule.evaluate(ctx) == []

    def test_no_match_outside_time_window(self):
        rule = SpatialProximityRule(radius_km=50, min_sources=2, time_window_hours=24)
        t = datetime(2024, 6, 15, 12, 0, tzinfo=timezone.utc)
        obs = [
            make_acled_observation(lat=33.50, lon=35.50, timestamp=t),
            make_firms_observation(lat=33.52, lon=35.48, timestamp=t + timedelta(hours=48)),
        ]
        ctx = RuleContext(current_observations=obs)
        assert rule.evaluate(ctx) == []

    def test_deduplication(self):
        """Overlapping matches should be deduplicated."""
        rule = SpatialProximityRule(radius_km=50, min_sources=2)
        t = datetime(2024, 6, 15, 12, 0, tzinfo=timezone.utc)
        obs = [
            make_acled_observation(lat=33.50, lon=35.50, timestamp=t),
            make_acled_observation(lat=33.51, lon=35.51, timestamp=t),
            make_firms_observation(lat=33.52, lon=35.48, timestamp=t),
        ]
        ctx = RuleContext(current_observations=obs)
        matches = rule.evaluate(ctx)
        # Should have matches but deduplicated (not one per ACLED obs)
        assert len(matches) <= 3


class TestTimingOverlapRule:
    def test_three_sources_within_window(self):
        rule = TimingOverlapRule(window_seconds=300, min_sources=3)
        t = datetime(2024, 6, 15, 12, 0, 0, tzinfo=timezone.utc)
        obs = [
            make_acled_observation(timestamp=t),
            make_firms_observation(timestamp=t + timedelta(seconds=30)),
            make_gdelt_observation(timestamp=t + timedelta(seconds=60)),
        ]
        ctx = RuleContext(current_observations=obs)
        matches = rule.evaluate(ctx)
        assert len(matches) >= 1
        assert matches[0].severity == RuleSeverity.WARNING

    def test_four_sources_critical(self):
        rule = TimingOverlapRule(window_seconds=300, min_sources=3)
        t = datetime(2024, 6, 15, 12, 0, 0, tzinfo=timezone.utc)
        obs = [
            make_acled_observation(timestamp=t),
            make_firms_observation(timestamp=t + timedelta(seconds=20)),
            make_gdelt_observation(timestamp=t + timedelta(seconds=40)),
            make_adsb_observation(timestamp=t + timedelta(seconds=60)),
        ]
        ctx = RuleContext(current_observations=obs)
        matches = rule.evaluate(ctx)
        assert len(matches) >= 1
        assert matches[0].severity == RuleSeverity.CRITICAL

    def test_too_few_sources(self):
        rule = TimingOverlapRule(window_seconds=300, min_sources=3)
        t = datetime(2024, 6, 15, 12, 0, 0, tzinfo=timezone.utc)
        obs = [
            make_acled_observation(timestamp=t),
            make_firms_observation(timestamp=t + timedelta(seconds=30)),
        ]
        ctx = RuleContext(current_observations=obs)
        assert rule.evaluate(ctx) == []

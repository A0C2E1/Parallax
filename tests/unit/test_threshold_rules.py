"""Tests for threshold-based trigger rules."""

from __future__ import annotations

from datetime import datetime, timedelta, timezone

import pytest

from services.rules_engine.engine import RuleContext, RuleSeverity
from services.rules_engine.rules.thresholds import (
    ConflictFatalityRule,
    FRPExtremeRule,
    HighConfidenceCluster,
    ObservationRateSpike,
)
from tests.fixtures.observations import make_acled_observation, make_firms_observation


class TestFRPExtremeRule:
    def test_fires_above_threshold(self):
        rule = FRPExtremeRule(frp_threshold_mw=500)
        obs = make_firms_observation(frp=800.0)
        ctx = RuleContext(current_observations=[obs])
        matches = rule.evaluate(ctx)
        assert len(matches) == 1
        assert matches[0].event_type == "thermal_anomaly_extreme"
        assert matches[0].confidence > 0.5

    def test_no_match_below_threshold(self):
        rule = FRPExtremeRule(frp_threshold_mw=500)
        obs = make_firms_observation(frp=100.0)
        ctx = RuleContext(current_observations=[obs])
        assert rule.evaluate(ctx) == []

    def test_flash_severity_extreme_frp(self):
        rule = FRPExtremeRule(frp_threshold_mw=500, flash_threshold_mw=1000)
        obs = make_firms_observation(frp=1200.0)
        ctx = RuleContext(current_observations=[obs])
        matches = rule.evaluate(ctx)
        assert len(matches) == 1
        assert matches[0].severity == RuleSeverity.CRITICAL

    def test_warning_severity_moderate_frp(self):
        rule = FRPExtremeRule(frp_threshold_mw=500, flash_threshold_mw=1000)
        obs = make_firms_observation(frp=600.0)
        ctx = RuleContext(current_observations=[obs])
        matches = rule.evaluate(ctx)
        assert matches[0].severity == RuleSeverity.WARNING


class TestConflictFatalityRule:
    def test_fires_above_threshold(self):
        rule = ConflictFatalityRule(fatality_threshold=10)
        obs = make_acled_observation(fatalities=25)
        ctx = RuleContext(current_observations=[obs])
        matches = rule.evaluate(ctx)
        assert len(matches) == 1
        assert "25 fatalities" in matches[0].explanation

    def test_no_match_below_threshold(self):
        rule = ConflictFatalityRule(fatality_threshold=10)
        obs = make_acled_observation(fatalities=3)
        ctx = RuleContext(current_observations=[obs])
        assert rule.evaluate(ctx) == []

    def test_flash_threshold(self):
        rule = ConflictFatalityRule(fatality_threshold=10, flash_threshold=50)
        obs = make_acled_observation(fatalities=60)
        ctx = RuleContext(current_observations=[obs])
        matches = rule.evaluate(ctx)
        assert matches[0].severity == RuleSeverity.CRITICAL


class TestObservationRateSpike:
    def test_no_spike_without_baseline(self):
        rule = ObservationRateSpike(spike_multiplier=3.0, min_count=5)
        obs = [make_firms_observation() for _ in range(20)]
        ctx = RuleContext(current_observations=obs)
        # First evaluation: no baseline yet
        assert rule.evaluate(ctx) == []

    def test_spike_after_baseline(self):
        rule = ObservationRateSpike(spike_multiplier=3.0, min_count=5)
        t = datetime(2024, 6, 15, 12, 0, tzinfo=timezone.utc)

        # Build baseline over 5 sweeps
        for i in range(5):
            obs = [make_firms_observation(timestamp=t + timedelta(hours=i)) for _ in range(10)]
            ctx = RuleContext(current_observations=obs)
            rule.evaluate(ctx)

        # Spike: 4x the baseline
        spike = [make_firms_observation(timestamp=t + timedelta(hours=10)) for _ in range(40)]
        ctx = RuleContext(current_observations=spike)
        matches = rule.evaluate(ctx)
        assert len(matches) >= 1
        assert "spike" in matches[0].explanation.lower()


class TestHighConfidenceCluster:
    def test_fires_with_cluster(self):
        rule = HighConfidenceCluster(confidence_threshold=0.8, min_cluster_size=5)
        obs = [make_firms_observation(frp=50, confidence="high") for _ in range(8)]
        # Override confidence_raw to be > 0.8
        for o in obs:
            o.confidence_raw = 0.85
        ctx = RuleContext(current_observations=obs)
        matches = rule.evaluate(ctx)
        assert len(matches) >= 1

    def test_no_match_below_cluster_size(self):
        rule = HighConfidenceCluster(confidence_threshold=0.8, min_cluster_size=5)
        obs = [make_firms_observation() for _ in range(3)]
        for o in obs:
            o.confidence_raw = 0.85
        ctx = RuleContext(current_observations=obs)
        assert rule.evaluate(ctx) == []

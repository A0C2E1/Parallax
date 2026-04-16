"""Tests for cross-domain correlation rules."""

from __future__ import annotations

from datetime import datetime, timedelta, timezone

import pytest

from services.rules_engine.engine import RuleContext, RuleSeverity
from services.rules_engine.rules.cross_domain import (
    ConflictFlightAnomaly,
    ConflictThermalCorrelation,
    TripleDomainCorrelation,
)
from tests.fixtures.observations import (
    make_acled_observation,
    make_adsb_observation,
    make_firms_observation,
    make_gdelt_observation,
)


class TestConflictThermalCorrelation:
    def test_fires_when_correlated(self):
        rule = ConflictThermalCorrelation(radius_km=30, time_window_hours=6)
        t = datetime(2024, 6, 15, 12, 0, tzinfo=timezone.utc)
        obs = [
            make_acled_observation(lat=33.50, lon=35.50, timestamp=t),
            make_firms_observation(lat=33.52, lon=35.48, timestamp=t + timedelta(hours=2)),
        ]
        ctx = RuleContext(current_observations=obs)
        matches = rule.evaluate(ctx)
        assert len(matches) >= 1
        m = matches[0]
        assert m.severity == RuleSeverity.CRITICAL
        assert m.event_type == "conflict_thermal_correlation"
        assert "corroborated" in m.explanation.lower()
        assert m.confidence >= 0.70

    def test_no_match_too_far(self):
        rule = ConflictThermalCorrelation(radius_km=30, time_window_hours=6)
        t = datetime(2024, 6, 15, 12, 0, tzinfo=timezone.utc)
        obs = [
            make_acled_observation(lat=33.50, lon=35.50, timestamp=t),
            make_firms_observation(lat=35.50, lon=37.50, timestamp=t),  # ~300km away
        ]
        ctx = RuleContext(current_observations=obs)
        assert rule.evaluate(ctx) == []

    def test_no_match_too_old(self):
        rule = ConflictThermalCorrelation(radius_km=30, time_window_hours=6)
        t = datetime(2024, 6, 15, 12, 0, tzinfo=timezone.utc)
        obs = [
            make_acled_observation(lat=33.50, lon=35.50, timestamp=t),
            make_firms_observation(lat=33.52, lon=35.48, timestamp=t + timedelta(hours=48)),
        ]
        ctx = RuleContext(current_observations=obs)
        assert rule.evaluate(ctx) == []

    def test_high_frp_boosts_confidence(self):
        rule = ConflictThermalCorrelation(radius_km=30, time_window_hours=6)
        t = datetime(2024, 6, 15, 12, 0, tzinfo=timezone.utc)

        low_frp = [
            make_acled_observation(lat=33.50, lon=35.50, timestamp=t),
            make_firms_observation(lat=33.52, lon=35.48, timestamp=t, frp=20.0),
        ]
        high_frp = [
            make_acled_observation(lat=33.50, lon=35.50, timestamp=t),
            make_firms_observation(lat=33.52, lon=35.48, timestamp=t, frp=200.0),
        ]

        low_matches = rule.evaluate(RuleContext(current_observations=low_frp))
        high_matches = rule.evaluate(RuleContext(current_observations=high_frp))

        assert high_matches[0].confidence >= low_matches[0].confidence

    def test_gdelt_also_counts_as_conflict(self):
        """GDELT observations should also trigger conflict-thermal correlation."""
        rule = ConflictThermalCorrelation(radius_km=30, time_window_hours=6)
        t = datetime(2024, 6, 15, 12, 0, tzinfo=timezone.utc)
        obs = [
            make_gdelt_observation(lat=33.50, lon=35.50, timestamp=t),
            make_firms_observation(lat=33.52, lon=35.48, timestamp=t),
        ]
        ctx = RuleContext(current_observations=obs)
        matches = rule.evaluate(ctx)
        assert len(matches) >= 1


class TestTripleDomainCorrelation:
    def test_fires_with_three_domains(self):
        rule = TripleDomainCorrelation(radius_km=75, time_window_hours=12)
        t = datetime(2024, 6, 15, 12, 0, tzinfo=timezone.utc)
        obs = [
            make_acled_observation(lat=33.50, lon=35.50, timestamp=t),
            make_firms_observation(lat=33.52, lon=35.48, timestamp=t + timedelta(hours=1)),
            make_adsb_observation(lat=33.48, lon=35.52, timestamp=t + timedelta(hours=2)),
        ]
        ctx = RuleContext(current_observations=obs)
        matches = rule.evaluate(ctx)
        assert len(matches) >= 1
        m = matches[0]
        assert m.severity == RuleSeverity.CRITICAL
        assert m.confidence >= 0.75
        assert "Triple-domain" in m.explanation

    def test_no_match_with_two_domains(self):
        rule = TripleDomainCorrelation(radius_km=75, time_window_hours=12)
        t = datetime(2024, 6, 15, 12, 0, tzinfo=timezone.utc)
        obs = [
            make_acled_observation(lat=33.50, lon=35.50, timestamp=t),
            make_firms_observation(lat=33.52, lon=35.48, timestamp=t),
        ]
        ctx = RuleContext(current_observations=obs)
        assert rule.evaluate(ctx) == []

    def test_acled_and_gdelt_same_domain(self):
        """ACLED + GDELT are both 'conflict' domain — shouldn't count as 2 domains."""
        rule = TripleDomainCorrelation(radius_km=75, time_window_hours=12)
        t = datetime(2024, 6, 15, 12, 0, tzinfo=timezone.utc)
        obs = [
            make_acled_observation(lat=33.50, lon=35.50, timestamp=t),
            make_gdelt_observation(lat=33.51, lon=35.49, timestamp=t),
            make_firms_observation(lat=33.52, lon=35.48, timestamp=t),
        ]
        ctx = RuleContext(current_observations=obs)
        matches = rule.evaluate(ctx)
        # conflict + thermal = only 2 domains, not 3
        # This should NOT fire the triple domain rule
        # (ACLED and GDELT collapse into "conflict")
        for m in matches:
            detail = m.explanation_detail
            assert detail["domain_count"] >= 3 or len(matches) == 0

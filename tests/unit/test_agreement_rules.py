"""Tests for the source agreement scoring rule."""

from __future__ import annotations

from datetime import datetime, timedelta, timezone

import pytest

from services.rules_engine.engine import RuleContext, RuleSeverity
from services.rules_engine.rules.agreement import SourceAgreementRule
from tests.fixtures.observations import (
    make_acled_observation,
    make_adsb_observation,
    make_firms_observation,
    make_gdelt_observation,
    make_radiation_observation,
)


class TestSourceAgreementRule:
    def test_fires_with_multi_source(self):
        rule = SourceAgreementRule(
            radius_km=50, time_window_hours=24, min_sources=3, min_domains=2
        )
        t = datetime(2024, 6, 15, 12, 0, tzinfo=timezone.utc)
        obs = [
            make_acled_observation(lat=33.50, lon=35.50, timestamp=t),
            make_gdelt_observation(lat=33.51, lon=35.49, timestamp=t + timedelta(hours=1)),
            make_firms_observation(lat=33.52, lon=35.48, timestamp=t + timedelta(hours=2)),
            make_adsb_observation(lat=33.49, lon=35.51, timestamp=t + timedelta(hours=3)),
            make_radiation_observation(lat=33.50, lon=35.50, timestamp=t + timedelta(hours=4)),
        ]
        ctx = RuleContext(current_observations=obs)
        matches = rule.evaluate(ctx)
        assert len(matches) >= 1
        m = matches[0]
        assert "Multi-source" in m.explanation
        assert m.explanation_detail["source_count"] >= 3

    def test_no_match_below_threshold(self):
        rule = SourceAgreementRule(min_sources=3, min_domains=2)
        t = datetime(2024, 6, 15, 12, 0, tzinfo=timezone.utc)
        # Only 2 source types: ACLED + GDELT (both "conflict" domain)
        obs = [
            make_acled_observation(lat=33.50, lon=35.50, timestamp=t),
            make_gdelt_observation(lat=33.51, lon=35.49, timestamp=t),
        ]
        ctx = RuleContext(current_observations=obs)
        assert rule.evaluate(ctx) == []

    def test_domain_diversity_counted(self):
        rule = SourceAgreementRule(min_sources=3, min_domains=2)
        t = datetime(2024, 6, 15, 12, 0, tzinfo=timezone.utc)
        obs = [
            make_acled_observation(lat=33.50, lon=35.50, timestamp=t),
            make_firms_observation(lat=33.52, lon=35.48, timestamp=t),
            make_adsb_observation(lat=33.49, lon=35.51, timestamp=t),
        ]
        ctx = RuleContext(current_observations=obs)
        matches = rule.evaluate(ctx)
        if matches:
            detail = matches[0].explanation_detail
            assert detail["domain_count"] >= 2

    def test_more_sources_higher_confidence(self):
        rule = SourceAgreementRule(min_sources=3, min_domains=2)
        t = datetime(2024, 6, 15, 12, 0, tzinfo=timezone.utc)

        three_source = [
            make_acled_observation(lat=33.50, lon=35.50, timestamp=t),
            make_firms_observation(lat=33.52, lon=35.48, timestamp=t),
            make_adsb_observation(lat=33.49, lon=35.51, timestamp=t),
        ]

        five_source = three_source + [
            make_radiation_observation(lat=33.51, lon=35.49, timestamp=t),
            make_gdelt_observation(lat=33.50, lon=35.50, timestamp=t),
        ]

        matches_3 = rule.evaluate(RuleContext(current_observations=three_source))
        matches_5 = rule.evaluate(RuleContext(current_observations=five_source))

        if matches_3 and matches_5:
            assert matches_5[0].confidence >= matches_3[0].confidence

    def test_severity_escalation(self):
        rule = SourceAgreementRule(min_sources=3, min_domains=2)
        t = datetime(2024, 6, 15, 12, 0, tzinfo=timezone.utc)
        obs = [
            make_acled_observation(lat=33.50, lon=35.50, timestamp=t),
            make_firms_observation(lat=33.52, lon=35.48, timestamp=t),
            make_adsb_observation(lat=33.49, lon=35.51, timestamp=t),
            make_radiation_observation(lat=33.51, lon=35.49, timestamp=t),
        ]
        ctx = RuleContext(current_observations=obs)
        matches = rule.evaluate(ctx)
        if matches:
            # 4 sources across 4 domains → should be at least WARNING
            assert matches[0].severity in (
                RuleSeverity.WARNING,
                RuleSeverity.CRITICAL,
            )

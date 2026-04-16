"""Tests for the core rules engine framework."""

from __future__ import annotations

from datetime import datetime, timezone

import pytest

from services.rules_engine.engine import (
    BaseRule,
    RuleContext,
    RuleMatch,
    RulesEngine,
    RuleSeverity,
    _source_to_domain,
)
from services.shared.schemas import ObservationRead, SourceType
from tests.fixtures.observations import make_acled_observation, make_firms_observation


# ---------------------------------------------------------------------------
# Concrete test rule
# ---------------------------------------------------------------------------

class AlwaysFiresRule(BaseRule):
    rule_id = "test_always"
    rule_name = "Always Fires"
    description = "Test rule that fires on every evaluation"
    severity = RuleSeverity.INFO
    priority = 50

    def evaluate(self, context: RuleContext) -> list[RuleMatch]:
        if not context.current_observations:
            return []
        return [
            RuleMatch(
                rule_id=self.rule_id,
                rule_name=self.rule_name,
                severity=self.severity,
                confidence=0.5,
                matched_observations=context.current_observations[:1],
                explanation="Test match",
                explanation_detail={"test": True},
                event_type="test_event",
            )
        ]


class HighPriorityRule(BaseRule):
    rule_id = "test_high_prio"
    rule_name = "High Priority"
    description = "Test"
    severity = RuleSeverity.CRITICAL
    priority = 1

    def evaluate(self, context: RuleContext) -> list[RuleMatch]:
        return []


class LowPriorityRule(BaseRule):
    rule_id = "test_low_prio"
    rule_name = "Low Priority"
    description = "Test"
    severity = RuleSeverity.INFO
    priority = 99

    def evaluate(self, context: RuleContext) -> list[RuleMatch]:
        return []


class CrashingRule(BaseRule):
    rule_id = "test_crash"
    rule_name = "Crasher"
    description = "Test"
    severity = RuleSeverity.INFO
    priority = 50

    def evaluate(self, context: RuleContext) -> list[RuleMatch]:
        raise RuntimeError("Kaboom!")


# ---------------------------------------------------------------------------
# Tests
# ---------------------------------------------------------------------------


class TestRegistration:
    def test_register_rule(self):
        engine = RulesEngine()
        engine.register(AlwaysFiresRule())
        assert len(engine.rules) == 1
        assert engine.rules[0].rule_id == "test_always"

    def test_priority_ordering(self):
        engine = RulesEngine()
        engine.register(LowPriorityRule())
        engine.register(HighPriorityRule())
        engine.register(AlwaysFiresRule())
        assert engine.rules[0].priority == 1
        assert engine.rules[-1].priority == 99

    def test_deregister(self):
        engine = RulesEngine()
        engine.register(AlwaysFiresRule())
        removed = engine.deregister("test_always")
        assert removed is not None
        assert len(engine.rules) == 0
        assert engine.deregister("nonexistent") is None


class TestEvaluation:
    def test_empty_context(self):
        engine = RulesEngine()
        engine.register(AlwaysFiresRule())
        ctx = RuleContext(current_observations=[])
        matches = engine.evaluate(ctx)
        assert matches == []

    def test_fires_with_observations(self):
        engine = RulesEngine()
        engine.register(AlwaysFiresRule())
        ctx = RuleContext(current_observations=[make_acled_observation()])
        matches = engine.evaluate(ctx)
        assert len(matches) == 1
        assert matches[0].rule_id == "test_always"

    def test_disabled_rules_skipped(self):
        rule = AlwaysFiresRule()
        rule.enabled = False
        engine = RulesEngine()
        engine.register(rule)
        ctx = RuleContext(current_observations=[make_acled_observation()])
        assert engine.evaluate(ctx) == []

    def test_crashing_rule_does_not_block(self):
        engine = RulesEngine()
        engine.register(CrashingRule())
        engine.register(AlwaysFiresRule())
        ctx = RuleContext(current_observations=[make_acled_observation()])
        matches = engine.evaluate(ctx)
        assert len(matches) == 1  # AlwaysFiresRule still runs


class TestMatchConversion:
    def test_matches_to_events(self):
        engine = RulesEngine()
        now = datetime(2024, 6, 15, 12, 0, tzinfo=timezone.utc)
        obs = make_acled_observation(timestamp=now)

        match = RuleMatch(
            rule_id="test",
            rule_name="Test",
            severity=RuleSeverity.WARNING,
            confidence=0.75,
            matched_observations=[obs],
            explanation="Test explanation",
            explanation_detail={"key": "value"},
            event_type="test_event",
            center_lat=50.45,
            center_lon=30.52,
            time_window_start=now,
            time_window_end=now,
        )

        events = engine.matches_to_candidate_events([match])
        assert len(events) == 1
        e = events[0]
        assert e.event_type_candidate == "test_event"
        assert e.alert_tier.value == "priority"
        assert e.confidence_score == 0.75
        assert e.source_count == 1
        assert e.explanation_summary == "Test explanation"


class TestDomainMapping:
    @pytest.mark.parametrize(
        "source,expected",
        [
            ("api_acled", "conflict"),
            ("api_gdelt", "conflict"),
            ("api_firms", "thermal"),
            ("api_adsb", "flight"),
            ("api_ais", "maritime"),
            ("api_radiation", "radiation"),
            ("api_gps_jamming", "electronic_warfare"),
            ("wifi_csi", "rf_local"),
            ("rf_flipper", "rf_local"),
            ("iss_ephemeris", "orbital"),
            ("api_noaa", "environmental"),
            ("sdr_hackrf", "sdr"),
            ("api_external", "other"),
            ("unknown_type", "other"),
        ],
    )
    def test_mapping(self, source: str, expected: str):
        assert _source_to_domain(source) == expected

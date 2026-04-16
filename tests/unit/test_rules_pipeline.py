"""Tests for the rules pipeline (integration of engine + delta + persistence)."""

from __future__ import annotations

from datetime import datetime, timedelta, timezone

import pytest

from services.rules_engine.pipeline import RulesPipeline
from tests.fixtures.observations import (
    make_acled_observation,
    make_adsb_observation,
    make_firms_observation,
    make_gdelt_observation,
)


class TestPipelineInitialisation:
    def test_default_rules_registered(self):
        pipeline = RulesPipeline()
        assert len(pipeline.engine.rules) == 10

    def test_configurable_thresholds(self):
        pipeline = RulesPipeline(config={"frp_threshold_mw": 200.0})
        frp_rule = next(
            r for r in pipeline.engine.rules if r.rule_id == "threshold_frp_extreme"
        )
        assert frp_rule.frp_threshold == 200.0


class TestRuleSummary:
    def test_format(self):
        pipeline = RulesPipeline()
        summary = pipeline.get_rule_summary()
        assert len(summary) == 10
        for entry in summary:
            assert "rule_id" in entry
            assert "rule_name" in entry
            assert "severity" in entry
            assert "priority" in entry
            assert "enabled" in entry

    def test_priority_sorted(self):
        pipeline = RulesPipeline()
        summary = pipeline.get_rule_summary()
        priorities = [s["priority"] for s in summary]
        assert priorities == sorted(priorities)


class TestORMConversion:
    def test_converts_observations(self):
        pipeline = RulesPipeline()
        t = datetime(2024, 6, 15, 12, 0, tzinfo=timezone.utc)

        # Simulate ORM objects with the same attributes as ObservationRead
        class MockORM:
            def __init__(self, **kwargs):
                for k, v in kwargs.items():
                    setattr(self, k, v)

        from uuid import uuid4

        orm_obs = [
            MockORM(
                observation_id=uuid4(),
                source_type="api_acled",
                source_name="acled",
                timestamp_start=t,
                timestamp_end=None,
                lat=50.0,
                lon=30.0,
                altitude_m=None,
                raw_payload_ref=None,
                signal_summary={"event_type": "Battles"},
                confidence_raw=0.8,
                metadata_={"test": True},
                sweep_id="sweep-test",
                ingested_at=t,
            )
        ]

        from services.rules_engine.pipeline import _orm_list_to_schemas

        schemas = _orm_list_to_schemas(orm_obs)
        assert len(schemas) == 1
        assert schemas[0].source_type == "api_acled"
        assert schemas[0].lat == 50.0


class TestPipelineRuleEvaluation:
    def test_conflict_thermal_detected(self):
        """Pipeline should detect conflict-thermal correlation."""
        pipeline = RulesPipeline()
        t = datetime(2024, 6, 15, 12, 0, tzinfo=timezone.utc)

        obs = [
            make_acled_observation(lat=33.50, lon=35.50, timestamp=t),
            make_firms_observation(lat=33.52, lon=35.48, timestamp=t + timedelta(hours=1), frp=800),
            make_gdelt_observation(lat=33.49, lon=35.51, timestamp=t + timedelta(hours=2)),
        ]

        from services.rules_engine.engine import RuleContext

        ctx = RuleContext(current_observations=obs)
        matches = pipeline.engine.evaluate(ctx)

        # Should find at least the conflict-thermal correlation
        conflict_thermal = [
            m for m in matches if m.rule_id == "cross_domain_conflict_thermal"
        ]
        assert len(conflict_thermal) >= 1
        assert conflict_thermal[0].severity.value == "flash"

    def test_frp_extreme_detected(self):
        pipeline = RulesPipeline()
        t = datetime(2024, 6, 15, 12, 0, tzinfo=timezone.utc)

        obs = [make_firms_observation(frp=900, timestamp=t)]

        from services.rules_engine.engine import RuleContext

        ctx = RuleContext(current_observations=obs)
        matches = pipeline.engine.evaluate(ctx)

        frp_matches = [m for m in matches if m.rule_id == "threshold_frp_extreme"]
        assert len(frp_matches) == 1

    def test_matches_converted_to_events(self):
        pipeline = RulesPipeline()
        t = datetime(2024, 6, 15, 12, 0, tzinfo=timezone.utc)

        obs = [
            make_acled_observation(lat=33.50, lon=35.50, timestamp=t),
            make_firms_observation(lat=33.52, lon=35.48, timestamp=t, frp=800),
        ]

        from services.rules_engine.engine import RuleContext

        ctx = RuleContext(current_observations=obs)
        matches = pipeline.engine.evaluate(ctx)
        events = pipeline.engine.matches_to_candidate_events(matches)

        assert len(events) >= 1
        for event in events:
            assert event.confidence_score >= 0.0
            assert event.confidence_score <= 1.0
            assert event.event_type_candidate
            assert event.model_version == pipeline.MODEL_VERSION
            assert event.explanation_summary

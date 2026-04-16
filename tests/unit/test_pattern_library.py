"""Tests for the pattern library: loading, scoring, persistence, and match stats."""

from __future__ import annotations

import json
from datetime import datetime, timezone

import pytest

from services.correlation.patterns import (
    DEFAULT_PATTERNS,
    PatternLibrary,
    PatternSignature,
)
from tests.fixtures.observations import (
    make_acled_observation,
    make_adsb_observation,
    make_firms_observation,
)


T0 = datetime(2024, 6, 15, 12, 0, 0, tzinfo=timezone.utc)


# ---------------------------------------------------------------------------
# Helpers
# ---------------------------------------------------------------------------

def _make_library(tmp_path) -> PatternLibrary:
    """Create a PatternLibrary backed by a temp file."""
    return PatternLibrary(library_path=str(tmp_path / "patterns.json"))


def _custom_pattern(**overrides) -> PatternSignature:
    """Create a custom test pattern with sensible defaults."""
    fields = dict(
        pattern_id="test_custom",
        name="Test Custom Pattern",
        description="For testing",
        category="military",
        expected_domains={"conflict": 0.8, "thermal": 0.6},
        spatial_type="point",
        typical_radius_km=10,
        temporal_type="instantaneous",
        typical_duration_hours=0.5,
        signal_thresholds={},
    )
    fields.update(overrides)
    return PatternSignature(**fields)


# ---------------------------------------------------------------------------
# Loading
# ---------------------------------------------------------------------------


class TestLoading:

    def test_default_patterns_loaded(self, tmp_path):
        """All 6 default patterns should be present in a fresh library."""
        lib = _make_library(tmp_path)
        assert len(lib.patterns) == len(DEFAULT_PATTERNS)
        for dp in DEFAULT_PATTERNS:
            assert dp.pattern_id in lib.patterns

    def test_add_custom_pattern(self, tmp_path):
        """Adding a pattern should make it retrievable."""
        lib = _make_library(tmp_path)
        p = _custom_pattern()
        lib.add_pattern(p)

        assert "test_custom" in lib.patterns
        assert lib.get_pattern("test_custom") is not None
        assert lib.get_pattern("test_custom")["name"] == "Test Custom Pattern"

    def test_remove_pattern(self, tmp_path):
        """Remove should delete the pattern."""
        lib = _make_library(tmp_path)
        lib.add_pattern(_custom_pattern())
        assert "test_custom" in lib.patterns

        removed = lib.remove_pattern("test_custom")
        assert removed is True
        assert "test_custom" not in lib.patterns
        assert lib.get_pattern("test_custom") is None

    def test_remove_nonexistent_returns_false(self, tmp_path):
        lib = _make_library(tmp_path)
        assert lib.remove_pattern("nonexistent_xyz") is False

    def test_save_load(self, tmp_path):
        """Pattern should persist across library instances."""
        path = str(tmp_path / "patterns.json")

        lib1 = PatternLibrary(library_path=path)
        lib1.add_pattern(_custom_pattern())
        lib1.save()

        # New instance from same path
        lib2 = PatternLibrary(library_path=path)
        assert "test_custom" in lib2.patterns
        assert lib2.patterns["test_custom"].name == "Test Custom Pattern"


# ---------------------------------------------------------------------------
# Scoring
# ---------------------------------------------------------------------------


class TestScoring:

    def test_score_perfect_match(self, tmp_path):
        """Event covering all expected domains should score high."""
        lib = _make_library(tmp_path)
        obs = [
            make_acled_observation(lat=50.0, lon=30.0, timestamp=T0),
            make_firms_observation(lat=50.0, lon=30.0, timestamp=T0),
            make_adsb_observation(lat=50.0, lon=30.0, timestamp=T0),
        ]

        results = lib.score_event(
            event_domains={"conflict", "thermal", "flight"},
            event_observations=obs,
            spatial_radius_km=10,
            duration_hours=0.5,
        )

        # Should match ballistic_missile_strike (expects conflict, thermal, flight)
        missile = next(
            (r for r in results if r["pattern_id"] == "ballistic_missile_strike"),
            None,
        )
        assert missile is not None
        assert missile["score"] > 0.6

    def test_score_partial_match(self, tmp_path):
        """Event missing one domain should score lower than perfect."""
        lib = _make_library(tmp_path)
        obs = [
            make_acled_observation(lat=50.0, lon=30.0, timestamp=T0),
            make_firms_observation(lat=50.0, lon=30.0, timestamp=T0),
        ]

        full_results = lib.score_event(
            event_domains={"conflict", "thermal", "flight"},
            event_observations=obs,
            spatial_radius_km=10,
            duration_hours=0.5,
        )
        partial_results = lib.score_event(
            event_domains={"conflict", "thermal"},  # Missing flight
            event_observations=obs,
            spatial_radius_km=10,
            duration_hours=0.5,
        )

        full_missile = next(
            (r for r in full_results if r["pattern_id"] == "ballistic_missile_strike"),
            None,
        )
        partial_missile = next(
            (r for r in partial_results if r["pattern_id"] == "ballistic_missile_strike"),
            None,
        )

        assert full_missile is not None
        assert partial_missile is not None
        assert full_missile["score"] > partial_missile["score"]

    def test_score_no_match(self, tmp_path):
        """Event with completely unrelated domains should score < 0.2."""
        lib = _make_library(tmp_path)
        obs = []

        results = lib.score_event(
            event_domains={"orbital", "sdr"},
            event_observations=obs,
            spatial_radius_km=1000,
            duration_hours=100,
        )

        # ballistic_missile_strike expects conflict + thermal — orbital/sdr won't match
        missile = next(
            (r for r in results if r["pattern_id"] == "ballistic_missile_strike"),
            None,
        )
        # Either absent (< 0.2 threshold filters it out) or very low
        if missile is not None:
            assert missile["score"] < 0.2

    def test_threshold_check_frp(self, tmp_path):
        """Observation with FRP above threshold should pass threshold check."""
        lib = _make_library(tmp_path)

        high_frp_obs = [
            make_firms_observation(lat=50.0, lon=30.0, timestamp=T0, frp=500.0),
            make_acled_observation(
                lat=50.0, lon=30.0, timestamp=T0,
                event_type="Explosions/Remote violence",
                sub_event_type="missile_impact",
            ),
        ]
        low_frp_obs = [
            make_firms_observation(lat=50.0, lon=30.0, timestamp=T0, frp=5.0),
            make_acled_observation(lat=50.0, lon=30.0, timestamp=T0),
        ]

        high_results = lib.score_event(
            event_domains={"conflict", "thermal"},
            event_observations=high_frp_obs,
            spatial_radius_km=10,
            duration_hours=0.5,
        )
        low_results = lib.score_event(
            event_domains={"conflict", "thermal"},
            event_observations=low_frp_obs,
            spatial_radius_km=10,
            duration_hours=0.5,
        )

        high_missile = next(
            (r for r in high_results if r["pattern_id"] == "ballistic_missile_strike"),
            None,
        )
        low_missile = next(
            (r for r in low_results if r["pattern_id"] == "ballistic_missile_strike"),
            None,
        )

        # High FRP should score better on thresholds
        if high_missile and low_missile:
            assert high_missile["score"] >= low_missile["score"]
        elif high_missile:
            assert high_missile["score"] > 0.2


# ---------------------------------------------------------------------------
# Match statistics
# ---------------------------------------------------------------------------


class TestMatchStats:

    def test_record_match_stats(self, tmp_path):
        """Recording a match should increment times_matched and update last_matched."""
        lib = _make_library(tmp_path)
        pid = "ballistic_missile_strike"

        initial = lib.patterns[pid].times_matched
        lib.record_match(pid, confidence=0.8, confirmed=False)

        assert lib.patterns[pid].times_matched == initial + 1
        assert lib.patterns[pid].last_matched is not None

    def test_record_match_updates_avg_confidence(self, tmp_path):
        lib = _make_library(tmp_path)
        # Use a fresh custom pattern to avoid shared-state mutation of DEFAULT_PATTERNS
        lib.add_pattern(_custom_pattern(pattern_id="avg_test"))

        lib.record_match("avg_test", confidence=0.6)
        lib.record_match("avg_test", confidence=0.8)

        # Average of 0.6 and 0.8 = 0.7
        assert abs(lib.patterns["avg_test"].avg_confidence_when_matched - 0.7) < 0.01

    def test_record_match_confirmed_increments(self, tmp_path):
        lib = _make_library(tmp_path)
        pid = "ballistic_missile_strike"

        lib.record_match(pid, confidence=0.8, confirmed=True)
        assert lib.patterns[pid].times_confirmed >= 1

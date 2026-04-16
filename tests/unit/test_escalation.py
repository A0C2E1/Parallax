"""Tests for regional escalation tracking."""

from __future__ import annotations

from datetime import datetime, timedelta, timezone

import pytest

from services.correlation.escalation import EscalationTracker, RegionStatus
from tests.fixtures.chain_data import make_escalation_scenario
from tests.fixtures.observations import make_acled_observation, make_firms_observation


NOW = datetime.now(timezone.utc)


# ---------------------------------------------------------------------------
# Helpers
# ---------------------------------------------------------------------------

def _make_tracker(**kwargs) -> EscalationTracker:
    """Create tracker with sensible test defaults."""
    defaults = dict(
        grid_size_deg=2.0,
        current_window_hours=48,
        baseline_window_hours=336,
    )
    defaults.update(kwargs)
    return EscalationTracker(**defaults)


def _make_baseline_obs(
    n: int,
    lat: float = 50.0,
    lon: float = 30.0,
    days_back: float = 14.0,
    current_hours: float = 48.0,
) -> list:
    """Spread n observations evenly across the baseline window."""
    start = NOW - timedelta(days=days_back) - timedelta(hours=current_hours)
    end = NOW - timedelta(hours=current_hours)
    span = (end - start).total_seconds()
    obs = []
    for i in range(n):
        frac = i / max(n - 1, 1)
        ts = start + timedelta(seconds=frac * span)
        obs.append(make_acled_observation(lat=lat, lon=lon, timestamp=ts))
    return obs


def _make_current_obs(
    n: int,
    lat: float = 50.0,
    lon: float = 30.0,
    hours: float = 48.0,
) -> list:
    """Spread n observations evenly across the current window."""
    start = NOW - timedelta(hours=hours)
    span = timedelta(hours=hours).total_seconds()
    obs = []
    for i in range(n):
        frac = i / max(n - 1, 1)
        ts = start + timedelta(seconds=frac * span)
        obs.append(make_acled_observation(lat=lat, lon=lon, timestamp=ts))
    return obs


# ---------------------------------------------------------------------------
# Tests
# ---------------------------------------------------------------------------


class TestEscalationStatus:

    def test_escalating_region(self):
        """Baseline 2/day, current 10/day -> escalating."""
        obs = make_escalation_scenario(baseline_rate=2, current_rate=10)
        tracker = _make_tracker()
        results = tracker.analyze(obs)

        escalating = [r for r in results if r.status == "escalating"]
        assert len(escalating) >= 1

        r = escalating[0]
        assert r.escalation_score > 0
        assert r.rate_change_pct > 0

    def test_de_escalating_region(self):
        """Baseline 10/day, current 2/day -> de_escalating."""
        obs = make_escalation_scenario(baseline_rate=10, current_rate=2)
        tracker = _make_tracker()
        results = tracker.analyze(obs)

        deesc = [r for r in results if r.status in ("de_escalating", "cooling")]
        assert len(deesc) >= 1

        r = deesc[0]
        assert r.escalation_score < 0 or r.status == "cooling"

    def test_new_hotspot(self):
        """No baseline, 8 current events -> new_hotspot."""
        # Place observations well within the 48h current window (use 44h)
        # to avoid timing edge cases from NOW drift between test and tracker
        obs = _make_current_obs(n=8, hours=44.0)

        tracker = _make_tracker()
        results = tracker.analyze(obs)

        hotspots = [r for r in results if r.status == "new_hotspot"]
        assert len(hotspots) >= 1
        assert hotspots[0].current_event_count >= 5

    def test_stable_region(self):
        """Consistent event rate -> stable."""
        # Roughly equal rates: baseline ~3/day, current ~3/day
        baseline = _make_baseline_obs(n=42)  # 42 events / 14 days = 3/day
        current = _make_current_obs(n=6)     # 6 events / 2 days = 3/day
        obs = baseline + current

        tracker = _make_tracker()
        results = tracker.analyze(obs)

        # Find the region for our observations
        region = next(
            (r for r in results if r.current_event_count > 0),
            None,
        )
        assert region is not None
        assert region.status == "stable"


class TestEscalationScore:

    def test_escalation_score_range(self):
        """Score should always be between -1 and 1."""
        # Extreme escalation
        obs_up = make_escalation_scenario(baseline_rate=1, current_rate=50)
        # Extreme de-escalation
        obs_down = make_escalation_scenario(baseline_rate=50, current_rate=1)

        tracker = _make_tracker()

        for obs in [obs_up, obs_down]:
            results = tracker.analyze(obs)
            for r in results:
                assert -1.0 <= r.escalation_score <= 1.0, (
                    f"Score {r.escalation_score} out of [-1, 1] range"
                )


class TestDomainExpansion:

    def test_domain_expansion(self):
        """New domain in current window that wasn't in baseline -> domain_expansion > 0."""
        # Baseline: only conflict (ACLED)
        baseline = _make_baseline_obs(n=28)

        # Current: conflict + thermal (FIRMS) — new domain
        current_start = NOW - timedelta(hours=48)
        current = [
            make_acled_observation(lat=50.0, lon=30.0, timestamp=current_start + timedelta(hours=i))
            for i in range(4)
        ] + [
            make_firms_observation(lat=50.0, lon=30.0, timestamp=current_start + timedelta(hours=i + 4))
            for i in range(4)
        ]

        obs = baseline + current

        tracker = _make_tracker()
        results = tracker.analyze(obs)

        region = next(
            (r for r in results if r.current_event_count > 0 and r.domain_expansion > 0),
            None,
        )
        assert region is not None, "Expected domain_expansion > 0 when new domain appears"
        assert region.current_domain_count >= 2

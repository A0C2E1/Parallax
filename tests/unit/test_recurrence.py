"""Tests for recurring event detection via autocorrelation analysis."""

from __future__ import annotations

import random
from datetime import datetime, timedelta, timezone

import numpy as np
import pytest

from services.correlation.recurrence import RecurrenceDetector, RecurringPattern
from tests.fixtures.chain_data import make_recurring_scenario
from tests.fixtures.observations import make_acled_observation, make_firms_observation


T0 = datetime(2024, 6, 1, 3, 0, 0, tzinfo=timezone.utc)
BASE_LAT, BASE_LON = 50.0, 30.0


class TestRecurrenceDetection:

    def test_daily_pattern(self):
        """Events at the same time for 7 consecutive days -> 24h recurrence."""
        obs = make_recurring_scenario(
            period_hours=24, n_periods=10, events_per_period=3,
            base_lat=BASE_LAT, base_lon=BASE_LON,
        )
        detector = RecurrenceDetector(grid_size_deg=1.0)
        patterns = detector.detect(obs, time_window_days=30)

        daily = [p for p in patterns if abs(p.period_hours - 24) < 1]
        assert len(daily) >= 1

        p = daily[0]
        assert p.autocorrelation >= RecurrenceDetector.MIN_AUTOCORRELATION
        assert p.event_count > 0
        assert p.confidence > 0.3

    def test_no_pattern(self):
        """Random timestamps spread over a month should yield no strong recurrence."""
        random.seed(42)
        obs = []
        for _ in range(30):
            ts = T0 + timedelta(
                days=random.uniform(0, 30),
                hours=random.uniform(0, 24),
            )
            lat = BASE_LAT + random.uniform(-0.3, 0.3)
            lon = BASE_LON + random.uniform(-0.3, 0.3)
            obs.append(make_acled_observation(lat=lat, lon=lon, timestamp=ts))

        detector = RecurrenceDetector(grid_size_deg=1.0)
        patterns = detector.detect(obs, time_window_days=30)

        # No strong patterns should be found (autocorrelation < threshold for random data)
        strong = [p for p in patterns if p.autocorrelation >= 0.5]
        assert len(strong) == 0

    def test_weekly_pattern(self):
        """Events every 7 days should detect 168h (weekly) recurrence."""
        obs = make_recurring_scenario(
            period_hours=168, n_periods=5, events_per_period=4,
            base_lat=BASE_LAT, base_lon=BASE_LON,
        )
        detector = RecurrenceDetector(grid_size_deg=1.0)
        patterns = detector.detect(obs, time_window_days=60)

        weekly = [p for p in patterns if abs(p.period_hours - 168) < 12]
        assert len(weekly) >= 1
        assert weekly[0].autocorrelation >= RecurrenceDetector.MIN_AUTOCORRELATION

    def test_min_occurrences(self):
        """Only 2 occurrences of a periodic signal should not be detected."""
        obs = make_recurring_scenario(
            period_hours=24, n_periods=2, events_per_period=1,
            base_lat=BASE_LAT, base_lon=BASE_LON,
        )
        detector = RecurrenceDetector(grid_size_deg=1.0)
        patterns = detector.detect(obs, time_window_days=30)

        # Too few observations to pass MIN_OCCURRENCES * 2 filter
        assert patterns == []


class TestAutocorrelation:

    def test_autocorrelation_computation(self):
        """Known periodic signal should have correct autocorrelation at its period."""
        detector = RecurrenceDetector()

        # Create a perfectly periodic signal: spike every 24 bins (= 24 hours)
        series = np.zeros(240)  # 10 days of hourly bins
        for i in range(10):
            series[i * 24] = 5.0

        ac = detector._autocorrelation(series, lag=24)
        assert ac > 0.5, f"Expected ac > 0.5 for periodic signal, got {ac}"

        # Half-period should have lower autocorrelation
        ac_half = detector._autocorrelation(series, lag=12)
        assert ac > ac_half

    def test_autocorrelation_constant_series(self):
        """Constant series should have ~0 autocorrelation (zero variance)."""
        detector = RecurrenceDetector()
        series = np.ones(100) * 3.0

        ac = detector._autocorrelation(series, lag=10)
        assert ac == 0.0  # var < 1e-10 → returns 0.0

    def test_count_period_occurrences(self):
        """Count should reflect how many windows have events."""
        detector = RecurrenceDetector()

        counts = np.zeros(72)  # 3 days of hourly bins
        counts[0] = 2    # Day 1 event
        counts[24] = 1   # Day 2 event
        counts[48] = 3   # Day 3 event

        active = detector._count_period_occurrences(counts, period=24)
        assert active == 3

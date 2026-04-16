"""Recurring event detection.

Identifies events that repeat at regular intervals:
- Daily patterns (artillery at same time each day)
- Weekly patterns (increased activity on specific days)
- Periodic campaigns (attack waves every N days)

Detection method:
1. Group events by geographic region (grid cells)
2. Build hourly time series of event counts per region
3. Compute autocorrelation at candidate periods
4. Significant autocorrelation peaks indicate recurring patterns
5. Score and report confirmed periodicities
"""

from __future__ import annotations

import logging
from collections import defaultdict
from dataclasses import dataclass
from datetime import datetime, timezone

import numpy as np


@dataclass
class RecurringPattern:
    """A detected recurring event pattern."""

    pattern_id: str
    region: str  # Grid cell key "lat,lon"
    center_lat: float
    center_lon: float
    period_hours: float
    confidence: float
    autocorrelation: float
    event_count: int
    first_occurrence: datetime
    last_occurrence: datetime
    source_types: set
    description: str


class RecurrenceDetector:
    """Detects periodically recurring events via autocorrelation analysis."""

    # Candidate periods to test (hours)
    CANDIDATE_PERIODS = [
        6, 12, 24, 48, 72,   # Sub-weekly
        168,                  # Weekly
        336,                  # Bi-weekly
        720,                  # Monthly (~30 days)
    ]

    MIN_OCCURRENCES = 3      # Minimum repetitions to declare recurrence
    MIN_AUTOCORRELATION = 0.3  # Minimum autocorrelation strength

    def __init__(self, grid_size_deg: float = 1.0):
        self.grid_size = grid_size_deg
        self.logger = logging.getLogger("recurrence_detector")

    def detect(self, observations: list, time_window_days: int = 30) -> list[RecurringPattern]:
        """Detect recurring patterns from observations.

        Groups observations by geographic grid cell, builds hourly time series,
        and tests autocorrelation at each candidate period.
        """
        # Filter to geo-located observations
        valid = [
            o for o in observations
            if getattr(o, "lat", None) is not None
            and getattr(o, "lon", None) is not None
            and getattr(o, "timestamp_start", None) is not None
        ]

        if len(valid) < self.MIN_OCCURRENCES * 2:
            return []

        grid = self._grid_observations(valid)
        patterns = []

        for cell_key, cell_obs in grid.items():
            if len(cell_obs) < self.MIN_OCCURRENCES * 2:
                continue
            cell_patterns = self._analyze_cell(cell_key, cell_obs)
            patterns.extend(cell_patterns)

        patterns.sort(key=lambda p: -p.confidence)
        self.logger.info(
            "Detected %d recurring patterns from %d observations",
            len(patterns), len(valid),
        )
        return patterns

    def _grid_observations(self, observations: list) -> dict[str, list]:
        """Group observations into geographic grid cells."""
        grid: dict[str, list] = defaultdict(list)
        for obs in observations:
            cell_lat = round(obs.lat / self.grid_size) * self.grid_size
            cell_lon = round(obs.lon / self.grid_size) * self.grid_size
            key = f"{cell_lat:.0f},{cell_lon:.0f}"
            grid[key].append(obs)
        return dict(grid)

    def _analyze_cell(self, cell_key: str, observations: list) -> list[RecurringPattern]:
        """Analyze a single grid cell for periodic patterns."""
        timestamps = sorted(o.timestamp_start for o in observations)
        t_min = timestamps[0]
        t_max = timestamps[-1]
        total_hours = (t_max - t_min).total_seconds() / 3600

        if total_hours < 48:
            return []

        # Build hourly event count time series
        n_bins = int(total_hours) + 1
        counts = np.zeros(n_bins)
        for ts in timestamps:
            bin_idx = int((ts - t_min).total_seconds() / 3600)
            if 0 <= bin_idx < n_bins:
                counts[bin_idx] += 1

        patterns = []

        for period_hours in self.CANDIDATE_PERIODS:
            if period_hours > total_hours / 2:
                continue

            lag = int(period_hours)
            if lag >= len(counts):
                continue

            ac = self._autocorrelation(counts, lag)

            if ac >= self.MIN_AUTOCORRELATION:
                occurrences = self._count_period_occurrences(counts, lag)

                if occurrences >= self.MIN_OCCURRENCES:
                    lat, lon = (float(x) for x in cell_key.split(","))
                    lat += self.grid_size / 2
                    lon += self.grid_size / 2

                    source_types = set()
                    for obs in observations:
                        st = obs.source_type if isinstance(obs.source_type, str) else obs.source_type.value
                        source_types.add(st)

                    confidence = min(
                        0.3 + ac * 0.4 + (occurrences / 10) * 0.3,
                        0.95,
                    )

                    period_label = self._format_period(period_hours)

                    patterns.append(RecurringPattern(
                        pattern_id=f"recur_{cell_key}_{period_hours}h",
                        region=cell_key,
                        center_lat=lat,
                        center_lon=lon,
                        period_hours=period_hours,
                        confidence=round(confidence, 4),
                        autocorrelation=round(ac, 4),
                        event_count=len(observations),
                        first_occurrence=timestamps[0],
                        last_occurrence=timestamps[-1],
                        source_types=source_types,
                        description=(
                            f"Recurring activity every ~{period_label} in region "
                            f"({cell_key}): {occurrences} cycles, {len(observations)} events, "
                            f"autocorrelation={ac:.2f}"
                        ),
                    ))

        return patterns

    def _autocorrelation(self, series: np.ndarray, lag: int) -> float:
        """Compute normalized autocorrelation at a specific lag."""
        n = len(series)
        if lag >= n:
            return 0.0
        mean = np.mean(series)
        var = np.var(series)
        if var < 1e-10:
            return 0.0
        ac = np.mean((series[: n - lag] - mean) * (series[lag:] - mean)) / var
        return float(ac)

    def _count_period_occurrences(self, counts: np.ndarray, period: int) -> int:
        """Count how many period-length windows have at least one event."""
        n_windows = len(counts) // period
        active = 0
        for i in range(n_windows):
            window = counts[i * period : (i + 1) * period]
            if np.sum(window) > 0:
                active += 1
        return active

    def _format_period(self, hours: float) -> str:
        """Human-readable period label."""
        if hours < 24:
            return f"{hours:.0f}h"
        days = hours / 24
        if days == 7:
            return "1 week"
        if days == 14:
            return "2 weeks"
        if 28 <= days <= 31:
            return "~1 month"
        return f"{days:.0f} days"

"""Regional escalation tracking.

Monitors activity levels across geographic regions and detects escalation
(increasing frequency/severity) or de-escalation (decreasing).

Approach:
1. Grid the observation space into regions (default 2-degree cells)
2. Compute activity metrics over a current window (48h) vs baseline (2 weeks)
3. Compare: event rate change, severity shift, domain expansion
4. Composite score: -1 (strong de-escalation) to +1 (strong escalation)
5. Classify: escalating, de-escalating, new_hotspot, cooling, stable

This is the "macro" view complementing the "micro" event chain detection.
"""

from __future__ import annotations

import logging
from collections import defaultdict
from dataclasses import dataclass
from datetime import datetime, timedelta, timezone

import numpy as np


@dataclass
class RegionStatus:
    """Activity status for a geographic region."""

    region_key: str
    center_lat: float
    center_lon: float

    # Current window metrics
    current_event_count: int = 0
    current_source_count: int = 0
    current_domain_count: int = 0
    current_avg_confidence: float = 0.0
    current_max_confidence: float = 0.0

    # Baseline (longer window) metrics
    baseline_event_rate: float = 0.0  # Events per day
    baseline_source_count: int = 0

    # Escalation metrics
    escalation_score: float = 0.0  # -1 (de-escalating) to +1 (escalating)
    rate_change_pct: float = 0.0
    severity_change: float = 0.0
    domain_expansion: int = 0

    # Classification
    status: str = "stable"  # escalating, de_escalating, stable, new_hotspot, cooling

    # Time bounds
    window_start: datetime | None = None
    window_end: datetime | None = None


# Domain mapping (shared with chain detector)
DOMAIN_MAP = {
    "api_acled": "conflict",
    "api_gdelt": "conflict",
    "historical_conflict": "conflict",
    "api_firms": "thermal",
    "api_noaa": "environmental",
    "api_adsb": "flight",
    "api_ais": "maritime",
    "iss_ephemeris": "orbital",
    "api_radiation": "radiation",
    "api_gps_jamming": "electronic_warfare",
    "wifi_csi": "rf_local",
    "rf_flipper": "rf_local",
    "sdr_hackrf": "sdr",
    "sdr_kraken": "sdr",
}


class EscalationTracker:
    """Tracks regional activity trends and flags escalation."""

    def __init__(
        self,
        grid_size_deg: float = 2.0,
        current_window_hours: float = 48,
        baseline_window_hours: float = 336,  # 2 weeks
    ):
        self.grid_size = grid_size_deg
        self.current_window = timedelta(hours=current_window_hours)
        self.baseline_window = timedelta(hours=baseline_window_hours)
        self.logger = logging.getLogger("escalation_tracker")

        # Thresholds
        self.escalation_threshold = 0.4
        self.de_escalation_threshold = -0.3
        self.new_hotspot_min_events = 5

    def analyze(self, observations: list) -> list[RegionStatus]:
        """Analyze all regions for escalation patterns.

        Returns list of RegionStatus sorted by escalation_score descending.
        """
        now = datetime.now(timezone.utc)
        current_cutoff = now - self.current_window
        baseline_cutoff = now - self.baseline_window

        current_obs = [
            o for o in observations
            if getattr(o, "timestamp_start", None) is not None
            and o.timestamp_start >= current_cutoff
        ]
        baseline_obs = [
            o for o in observations
            if getattr(o, "timestamp_start", None) is not None
            and o.timestamp_start >= baseline_cutoff
            and o.timestamp_start < current_cutoff
        ]

        current_grid = self._grid(current_obs)
        baseline_grid = self._grid(baseline_obs)

        all_regions = set(list(current_grid.keys()) + list(baseline_grid.keys()))

        results = []
        for region_key in all_regions:
            current = current_grid.get(region_key, [])
            baseline = baseline_grid.get(region_key, [])
            status = self._analyze_region(region_key, current, baseline)
            if status.status != "stable" or status.current_event_count > 0:
                results.append(status)

        results.sort(key=lambda r: -r.escalation_score)

        escalating = sum(1 for r in results if r.status == "escalating")
        deesc = sum(1 for r in results if r.status == "de_escalating")
        hotspots = sum(1 for r in results if r.status == "new_hotspot")
        self.logger.info(
            "Escalation: %d regions, %d escalating, %d de-escalating, %d hotspots",
            len(results), escalating, deesc, hotspots,
        )
        return results

    def get_escalating_regions(self, observations: list) -> list[RegionStatus]:
        """Return only escalating and new hotspot regions."""
        return [
            r for r in self.analyze(observations)
            if r.status in ("escalating", "new_hotspot")
        ]

    # ------------------------------------------------------------------
    # Internal
    # ------------------------------------------------------------------

    def _grid(self, observations: list) -> dict[str, list]:
        """Group observations into geographic grid cells."""
        grid: dict[str, list] = defaultdict(list)
        for obs in observations:
            if getattr(obs, "lat", None) is None:
                continue
            cell_lat = round(obs.lat / self.grid_size) * self.grid_size
            cell_lon = round(obs.lon / self.grid_size) * self.grid_size
            key = f"{cell_lat:.0f},{cell_lon:.0f}"
            grid[key].append(obs)
        return dict(grid)

    def _analyze_region(self, region_key: str, current: list,
                        baseline: list) -> RegionStatus:
        """Analyze a single region for escalation."""
        lat, lon = (float(x) for x in region_key.split(","))
        lat += self.grid_size / 2
        lon += self.grid_size / 2

        status = RegionStatus(
            region_key=region_key,
            center_lat=lat,
            center_lon=lon,
        )

        # ---- Current window metrics ----
        status.current_event_count = len(current)
        current_sources = set()
        current_domains = set()
        current_confs = []

        for obs in current:
            st = obs.source_type if isinstance(obs.source_type, str) else obs.source_type.value
            current_sources.add(st)
            current_domains.add(DOMAIN_MAP.get(st, "other"))
            if obs.confidence_raw:
                current_confs.append(obs.confidence_raw)

        status.current_source_count = len(current_sources)
        status.current_domain_count = len(current_domains)
        status.current_avg_confidence = float(np.mean(current_confs)) if current_confs else 0.0
        status.current_max_confidence = float(max(current_confs)) if current_confs else 0.0

        if current:
            times = [o.timestamp_start for o in current if o.timestamp_start]
            if times:
                status.window_start = min(times)
                status.window_end = max(times)

        # ---- Baseline metrics ----
        baseline_days = self.baseline_window.total_seconds() / 86400
        current_days = self.current_window.total_seconds() / 86400

        status.baseline_event_rate = len(baseline) / baseline_days if baseline_days > 0 else 0
        current_rate = len(current) / current_days if current_days > 0 else 0

        baseline_sources = set()
        baseline_domains = set()
        baseline_confs = []

        for obs in baseline:
            st = obs.source_type if isinstance(obs.source_type, str) else obs.source_type.value
            baseline_sources.add(st)
            baseline_domains.add(DOMAIN_MAP.get(st, "other"))
            if obs.confidence_raw:
                baseline_confs.append(obs.confidence_raw)

        status.baseline_source_count = len(baseline_sources)

        # ---- Escalation scoring ----

        # Rate change (% change in events per day)
        if status.baseline_event_rate > 0:
            status.rate_change_pct = round(
                ((current_rate - status.baseline_event_rate) / status.baseline_event_rate) * 100,
                1,
            )
        elif current_rate > 0:
            status.rate_change_pct = 100.0  # New activity

        # Severity change (shift in avg confidence)
        baseline_avg = float(np.mean(baseline_confs)) if baseline_confs else 0.0
        status.severity_change = round(status.current_avg_confidence - baseline_avg, 4)

        # Domain expansion (new domains not in baseline)
        status.domain_expansion = len(current_domains - baseline_domains) if baseline_domains else len(current_domains)

        # Composite score: rate (50%) + severity (25%) + domain expansion (25%)
        rate_factor = min(max(status.rate_change_pct / 200, -1.0), 1.0) * 0.50
        severity_factor = min(max(status.severity_change * 2, -1.0), 1.0) * 0.25
        domain_factor = min(status.domain_expansion / 2, 1.0) * 0.25
        status.escalation_score = round(rate_factor + severity_factor + domain_factor, 4)

        # Classification
        if not baseline and len(current) >= self.new_hotspot_min_events:
            status.status = "new_hotspot"
        elif status.escalation_score >= self.escalation_threshold:
            status.status = "escalating"
        elif status.escalation_score <= self.de_escalation_threshold:
            status.status = "de_escalating"
        elif (
            current_rate < status.baseline_event_rate * 0.3
            and status.baseline_event_rate > 1
        ):
            status.status = "cooling"
        else:
            status.status = "stable"

        return status

"""Source data quality monitoring.

Tracks per-source metrics across sweep cycles:
- Fetch success rate (% of sweeps where source returned data)
- Data freshness (age of most recent observation)
- Observation volume trend (increasing, stable, decreasing)
- Confidence distribution (score histogram)
- Geographic coverage (% of observations with valid coordinates)
- Schema compliance (% with all expected signal_summary fields)
"""

from __future__ import annotations

import logging
from collections import defaultdict, deque
from dataclasses import dataclass, field
from datetime import datetime, timedelta, timezone


@dataclass
class SourceQualityMetrics:
    """Per-source quality metrics accumulated across sweep cycles."""

    source_type: str
    window_hours: float = 24.0

    # Availability
    sweeps_attempted: int = 0
    sweeps_succeeded: int = 0
    sweeps_failed: int = 0
    last_success: datetime | None = None
    last_failure: datetime | None = None
    last_error: str = ""

    # Volume
    observations_total: int = 0
    observations_last_hour: int = 0
    observations_last_day: int = 0
    volume_trend: str = "stable"  # increasing, decreasing, stable, no_data

    # Quality
    avg_confidence: float = 0.0
    confidence_distribution: dict = field(default_factory=dict)
    geo_coverage_pct: float = 0.0
    schema_compliance_pct: float = 0.0

    # Freshness
    data_age_seconds: float = 0.0

    @property
    def success_rate(self) -> float:
        if self.sweeps_attempted == 0:
            return 0.0
        return self.sweeps_succeeded / self.sweeps_attempted

    @property
    def health_status(self) -> str:
        """Derive health status from metrics."""
        if self.sweeps_attempted == 0:
            return "unknown"
        if self.success_rate >= 0.9 and self.data_age_seconds < 3600:
            return "healthy"
        if self.success_rate >= 0.5:
            return "degraded"
        return "unhealthy"


class SourceQualityMonitor:
    """Monitors data quality across all data sources."""

    # Expected signal_summary fields per source type (for schema compliance)
    EXPECTED_FIELDS: dict[str, list[str]] = {
        "api_acled": ["event_type", "fatalities", "country"],
        "api_gdelt": ["domain", "tone"],
        "api_firms": ["fire_radiative_power_MW", "brightness_ti4_K", "confidence"],
        "api_adsb": ["icao24", "callsign", "baro_altitude_m"],
        "api_ais": ["mmsi", "ship_name"],
        "iss_ephemeris": ["object_name", "altitude_km"],
        "api_radiation": ["value", "unit"],
        "api_noaa": ["event", "severity"],
        "api_gps_jamming": ["degradation_ratio", "total_aircraft"],
        "wifi_csi": ["rssi_dbm", "subcarrier_count"],
        "rf_flipper": ["frequency_hz", "signal_strength_dbm"],
        "sdr_hackrf": ["center_frequency_hz", "signals_detected"],
        "sdr_kraken": ["bearing_deg", "frequency_hz"],
    }

    def __init__(self):
        self.logger = logging.getLogger("source_quality")
        self._metrics: dict[str, SourceQualityMetrics] = {}
        self._recent_volumes: dict[str, deque] = defaultdict(
            lambda: deque(maxlen=100)
        )

    def record_sweep(
        self,
        source_type: str,
        success: bool,
        observation_count: int,
        error: str = "",
    ):
        """Record a sweep result for a source."""
        m = self._ensure_metrics(source_type)
        m.sweeps_attempted += 1

        if success:
            m.sweeps_succeeded += 1
            m.last_success = datetime.now(timezone.utc)
        else:
            m.sweeps_failed += 1
            m.last_failure = datetime.now(timezone.utc)
            m.last_error = error[:200]

        m.observations_total += observation_count
        self._recent_volumes[source_type].append(observation_count)

        # Compute volume trend from recent history
        volumes = list(self._recent_volumes[source_type])
        if len(volumes) >= 5:
            recent_avg = sum(volumes[-3:]) / 3
            older_avg = sum(volumes[-6:-3]) / 3 if len(volumes) >= 6 else recent_avg
            if older_avg > 0:
                if recent_avg > older_avg * 1.5:
                    m.volume_trend = "increasing"
                elif recent_avg < older_avg * 0.5:
                    m.volume_trend = "decreasing"
                else:
                    m.volume_trend = "stable"
            elif recent_avg > 0:
                m.volume_trend = "increasing"
            else:
                m.volume_trend = "no_data"

    def analyze_observations(self, source_type: str, observations: list):
        """Analyze observation quality for a batch from a single source."""
        m = self._ensure_metrics(source_type)
        if not observations:
            return

        now = datetime.now(timezone.utc)

        # Confidence distribution
        confidences = [
            o.confidence_raw for o in observations if o.confidence_raw is not None
        ]
        if confidences:
            m.avg_confidence = sum(confidences) / len(confidences)
            m.confidence_distribution = {}
            buckets = [
                ("0.0-0.2", 0.0, 0.2),
                ("0.2-0.4", 0.2, 0.4),
                ("0.4-0.6", 0.4, 0.6),
                ("0.6-0.8", 0.6, 0.8),
                ("0.8-1.0", 0.8, 1.01),
            ]
            for label, low, high in buckets:
                m.confidence_distribution[label] = sum(
                    1 for c in confidences if low <= c < high
                )

        # Geographic coverage
        has_geo = sum(1 for o in observations if o.lat is not None and o.lon is not None)
        m.geo_coverage_pct = has_geo / len(observations)

        # Schema compliance
        expected = self.EXPECTED_FIELDS.get(source_type, [])
        if expected:
            compliant = 0
            for obs in observations:
                ss = obs.signal_summary or {}
                if all(k in ss for k in expected):
                    compliant += 1
            m.schema_compliance_pct = compliant / len(observations)
        else:
            m.schema_compliance_pct = 1.0  # No schema to check

        # Data freshness
        timestamps = [o.timestamp_start for o in observations if o.timestamp_start]
        if timestamps:
            latest = max(timestamps)
            if latest.tzinfo is None:
                latest = latest.replace(tzinfo=timezone.utc)
            m.data_age_seconds = (now - latest).total_seconds()

        # Volume counts
        m.observations_last_hour = sum(
            1
            for o in observations
            if o.timestamp_start
            and (now - o.timestamp_start.replace(tzinfo=timezone.utc) if o.timestamp_start.tzinfo is None else now - o.timestamp_start).total_seconds() < 3600
        )
        m.observations_last_day = len(observations)

    def get_all_metrics(self) -> dict[str, dict]:
        """Get quality metrics for all monitored sources."""
        return {
            st: self._serialize(m)
            for st, m in sorted(self._metrics.items())
        }

    def get_source_metrics(self, source_type: str) -> dict | None:
        """Get quality metrics for a single source."""
        m = self._metrics.get(source_type)
        return self._serialize(m) if m else None

    def get_health_summary(self) -> dict:
        """Summary of source health across the system."""
        statuses = [m.health_status for m in self._metrics.values()]
        return {
            "total_sources": len(self._metrics),
            "healthy": statuses.count("healthy"),
            "degraded": statuses.count("degraded"),
            "unhealthy": statuses.count("unhealthy"),
            "unknown": statuses.count("unknown"),
            "sources": {
                st: m.health_status for st, m in sorted(self._metrics.items())
            },
        }

    def _ensure_metrics(self, source_type: str) -> SourceQualityMetrics:
        if source_type not in self._metrics:
            self._metrics[source_type] = SourceQualityMetrics(
                source_type=source_type
            )
        return self._metrics[source_type]

    def _serialize(self, m: SourceQualityMetrics) -> dict:
        return {
            "source_type": m.source_type,
            "health_status": m.health_status,
            "success_rate": round(m.success_rate, 3),
            "sweeps_attempted": m.sweeps_attempted,
            "sweeps_succeeded": m.sweeps_succeeded,
            "sweeps_failed": m.sweeps_failed,
            "last_success": m.last_success.isoformat() if m.last_success else None,
            "last_failure": m.last_failure.isoformat() if m.last_failure else None,
            "last_error": m.last_error,
            "observations_total": m.observations_total,
            "observations_last_hour": m.observations_last_hour,
            "observations_last_day": m.observations_last_day,
            "avg_confidence": round(m.avg_confidence, 3),
            "confidence_distribution": m.confidence_distribution,
            "geo_coverage_pct": round(m.geo_coverage_pct, 3),
            "schema_compliance_pct": round(m.schema_compliance_pct, 3),
            "data_age_seconds": round(m.data_age_seconds, 0),
            "volume_trend": m.volume_trend,
        }


# ---------------------------------------------------------------------------
# Singleton
# ---------------------------------------------------------------------------

_monitor: SourceQualityMonitor | None = None


def get_quality_monitor() -> SourceQualityMonitor:
    """Get or create the singleton SourceQualityMonitor."""
    global _monitor
    if _monitor is None:
        _monitor = SourceQualityMonitor()
    return _monitor

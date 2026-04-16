"""End-to-end latency instrumentation for the sensor pipeline.

Tracks how long it takes for a sensor event to travel from generation
through ingestion, database persistence, and API/WebSocket delivery.

The evaluation target is **< 5 s** for live CSI and Flipper data.

Usage::

    from services.shared.timing import get_latency_tracker, LatencyMeasurement

    tracker = get_latency_tracker()
    tracker.record(LatencyMeasurement(
        observation_id="...",
        source_type="wifi_csi",
        sensor_timestamp=...,
        ingestion_timestamp=...,
        db_timestamp=...,
    ))

    stats = tracker.get_stats()
    # stats["under_5s_pct"]  → 99.2
"""

from __future__ import annotations

import logging
from collections import deque
from dataclasses import dataclass
from datetime import datetime

logger = logging.getLogger("latency_tracker")


# ======================================================================
# Measurement
# ======================================================================


@dataclass
class LatencyMeasurement:
    """Single observation's journey through the pipeline."""

    observation_id: str
    source_type: str

    sensor_timestamp: datetime  # when the sensor generated the event
    ingestion_timestamp: datetime  # when the ingestion service received it
    db_timestamp: datetime  # when persisted to PostgreSQL

    api_timestamp: datetime | None = None  # when served by REST API
    ws_timestamp: datetime | None = None  # when pushed via WebSocket

    @property
    def ingestion_latency_ms(self) -> float:
        return (self.ingestion_timestamp - self.sensor_timestamp).total_seconds() * 1000

    @property
    def db_latency_ms(self) -> float:
        return (self.db_timestamp - self.sensor_timestamp).total_seconds() * 1000

    @property
    def total_latency_ms(self) -> float:
        end = self.ws_timestamp or self.api_timestamp or self.db_timestamp
        return (end - self.sensor_timestamp).total_seconds() * 1000


# ======================================================================
# Tracker
# ======================================================================


class LatencyTracker:
    """Rolling-window latency statistics."""

    def __init__(self, window_size: int = 1000) -> None:
        self._measurements: deque[LatencyMeasurement] = deque(maxlen=window_size)

    def record(self, measurement: LatencyMeasurement) -> None:
        self._measurements.append(measurement)

        if len(self._measurements) % 100 == 0:
            stats = self.get_stats()
            logger.info(
                "Latency (n=%d): ingestion p50=%sms  total p50=%sms p95=%sms  <5s=%.1f%%",
                stats["count"],
                stats["ingestion_p50"],
                stats["total_p50"],
                stats["total_p95"],
                stats["under_5s_pct"],
            )

    def get_stats(self) -> dict:
        """Compute percentile statistics over the rolling window."""
        if not self._measurements:
            return {
                "count": 0,
                "ingestion_mean": 0,
                "ingestion_p50": 0,
                "ingestion_p95": 0,
                "db_mean": 0,
                "db_p50": 0,
                "db_p95": 0,
                "total_mean": 0,
                "total_p50": 0,
                "total_p95": 0,
                "total_max": 0,
                "under_5s_pct": 100.0,
            }

        ingestion = sorted(m.ingestion_latency_ms for m in self._measurements)
        db = sorted(m.db_latency_ms for m in self._measurements)
        total = sorted(m.total_latency_ms for m in self._measurements)
        n = len(total)

        return {
            "count": n,
            "ingestion_mean": round(_mean(ingestion), 1),
            "ingestion_p50": round(_percentile(ingestion, 50), 1),
            "ingestion_p95": round(_percentile(ingestion, 95), 1),
            "db_mean": round(_mean(db), 1),
            "db_p50": round(_percentile(db, 50), 1),
            "db_p95": round(_percentile(db, 95), 1),
            "total_mean": round(_mean(total), 1),
            "total_p50": round(_percentile(total, 50), 1),
            "total_p95": round(_percentile(total, 95), 1),
            "total_max": round(total[-1], 1),
            "under_5s_pct": round(
                sum(1 for t in total if t < 5000) / n * 100, 1
            ),
        }


# ======================================================================
# Singleton
# ======================================================================

_tracker = LatencyTracker()


def get_latency_tracker() -> LatencyTracker:
    return _tracker


# ======================================================================
# Pure-Python percentile (avoids numpy import at module level)
# ======================================================================


def _mean(sorted_vals: list[float]) -> float:
    return sum(sorted_vals) / len(sorted_vals) if sorted_vals else 0.0


def _percentile(sorted_vals: list[float], pct: float) -> float:
    if not sorted_vals:
        return 0.0
    k = (len(sorted_vals) - 1) * pct / 100.0
    lo = int(k)
    hi = lo + 1
    if hi >= len(sorted_vals):
        return sorted_vals[-1]
    frac = k - lo
    return sorted_vals[lo] * (1 - frac) + sorted_vals[hi] * frac

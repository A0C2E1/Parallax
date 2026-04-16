"""Model version performance tracker.

Records evaluation metrics per model version so performance can be
compared across updates.  Answers: *"Did the latest model update
improve or degrade system performance?"*

Stores a ``performance_history.json`` alongside evaluation reports.
"""

from __future__ import annotations

import json
import logging
from dataclasses import asdict, dataclass
from datetime import datetime, timezone
from pathlib import Path

logger = logging.getLogger("performance_tracker")


# ======================================================================
# Record
# ======================================================================


@dataclass
class PerformanceRecord:
    model_version: str
    evaluation_run_id: str
    timestamp: str
    detection_rate: float
    precision: float
    f1_score: float
    false_positive_rate: float
    mean_delay_hours: float
    total_events: int
    notes: str = ""


# ======================================================================
# Tracker
# ======================================================================


class PerformanceTracker:
    """JSON-backed performance history for model versions."""

    def __init__(self, tracking_dir: str = "docs/evaluation") -> None:
        self.tracking_dir = Path(tracking_dir)
        self.tracking_dir.mkdir(parents=True, exist_ok=True)
        self.history_path = self.tracking_dir / "performance_history.json"
        self._history: list[dict] = []
        self._load()

    # ------------------------------------------------------------------
    # Persistence
    # ------------------------------------------------------------------

    def _load(self) -> None:
        if self.history_path.exists():
            try:
                with open(self.history_path) as f:
                    self._history = json.load(f)
            except (json.JSONDecodeError, OSError):
                self._history = []

    def _save(self) -> None:
        with open(self.history_path, "w") as f:
            json.dump(self._history, f, indent=2, default=str)

    # ------------------------------------------------------------------
    # Recording
    # ------------------------------------------------------------------

    def record(self, metrics, model_version: str, notes: str = "") -> None:
        """Append an evaluation result for *model_version*."""
        rec = PerformanceRecord(
            model_version=model_version,
            evaluation_run_id=metrics.run_id,
            timestamp=datetime.now(timezone.utc).isoformat(),
            detection_rate=round(metrics.detection_rate, 4),
            precision=round(metrics.precision, 4),
            f1_score=round(metrics.f1_score, 4),
            false_positive_rate=round(metrics.false_positive_rate, 4),
            mean_delay_hours=round(metrics.mean_detection_delay_hours, 2),
            total_events=metrics.total_candidate_events,
            notes=notes,
        )
        self._history.append(asdict(rec))
        self._save()
        logger.info(
            "Recorded: %s  F1=%.3f  recall=%.1f%%  precision=%.1f%%",
            model_version,
            rec.f1_score,
            rec.detection_rate * 100,
            rec.precision * 100,
        )

    # ------------------------------------------------------------------
    # Queries
    # ------------------------------------------------------------------

    def get_history(self, model_version: str | None = None) -> list[dict]:
        """All records, optionally filtered to one version."""
        if model_version:
            return [
                r for r in self._history if r["model_version"] == model_version
            ]
        return list(self._history)

    def get_trend(
        self, metric: str = "f1_score", last_n: int = 10
    ) -> list[dict]:
        """Return the last *N* values of *metric* for trend analysis."""
        return [
            {
                "timestamp": r["timestamp"],
                "model_version": r["model_version"],
                "value": r.get(metric, 0),
            }
            for r in self._history[-last_n:]
        ]

    def compare_versions(self, version_a: str, version_b: str) -> dict:
        """Compare the latest result for two model versions."""
        recs_a = self.get_history(version_a)
        recs_b = self.get_history(version_b)

        if not recs_a or not recs_b:
            return {"error": "Insufficient data for comparison"}

        a = recs_a[-1]
        b = recs_b[-1]

        return {
            "version_a": version_a,
            "version_b": version_b,
            "f1_delta": round(b["f1_score"] - a["f1_score"], 4),
            "precision_delta": round(b["precision"] - a["precision"], 4),
            "recall_delta": round(
                b["detection_rate"] - a["detection_rate"], 4
            ),
            "fp_rate_delta": round(
                b["false_positive_rate"] - a["false_positive_rate"], 4
            ),
            "improved": b["f1_score"] > a["f1_score"],
            "details_a": a,
            "details_b": b,
        }

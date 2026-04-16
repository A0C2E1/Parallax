"""Historical replay evaluation engine.

Replays historical data through the full pipeline (rules + ML + correlation)
and compares system outputs against known ground-truth labels.

Evaluation workflow:

1. Select a time range (and optional bounding box).
2. Load historical reference events (ground truth).
3. Load observations from that period.
4. Feed observations through the rules engine.
5. Match generated Candidate Events against reference events.
6. Compute metrics: detection rate, precision, F1, confidence calibration,
   timing accuracy, per-tier breakdown.
"""

from __future__ import annotations

import logging
from dataclasses import asdict, dataclass, field
from datetime import datetime, timedelta, timezone

import numpy as np
from sqlalchemy.ext.asyncio import AsyncSession

from services.shared.geo_utils import haversine
from services.shared.schemas import ObservationRead

logger = logging.getLogger("replay_evaluator")


# ======================================================================
# Result data types
# ======================================================================


@dataclass
class MatchResult:
    """A match between a Candidate Event and a Historical Reference Event."""

    candidate_event: dict
    reference_event: dict
    distance_km: float
    time_delta_hours: float
    match_quality: float  # 0–1


@dataclass
class EvaluationMetrics:
    """Full evaluation metrics for a replay run."""

    run_id: str
    timestamp: str
    time_range_start: str
    time_range_end: str

    total_reference_events: int = 0
    total_candidate_events: int = 0
    true_positives: int = 0
    false_positives: int = 0
    false_negatives: int = 0

    detection_rate: float = 0.0  # recall
    precision: float = 0.0
    false_positive_rate: float = 0.0
    f1_score: float = 0.0

    confidence_calibration: dict = field(default_factory=dict)

    mean_detection_delay_hours: float = 0.0
    median_detection_delay_hours: float = 0.0

    by_tier: dict = field(default_factory=dict)
    by_event_class: dict = field(default_factory=dict)

    matches: list = field(default_factory=list)


# ======================================================================
# Evaluator
# ======================================================================


class ReplayEvaluator:
    """Evaluate system performance by replaying historical data."""

    def __init__(
        self,
        match_radius_km: float = 50.0,
        match_time_hours: float = 24.0,
    ) -> None:
        self.match_radius = match_radius_km
        self.match_time = match_time_hours

    # ------------------------------------------------------------------
    # Main entry point
    # ------------------------------------------------------------------

    async def evaluate(
        self,
        session: AsyncSession,
        time_start: datetime,
        time_end: datetime,
        bbox: tuple[float, float, float, float] | None = None,
    ) -> EvaluationMetrics:
        """Run a full replay evaluation for a time range."""
        from services.db.repository import (
            get_candidate_events,
            get_historical_events,
            get_observations,
        )
        from services.rules_engine.engine import RuleContext
        from services.rules_engine.pipeline import RulesPipeline

        run_id = f"eval_{datetime.now().strftime('%Y%m%d_%H%M%S')}"
        logger.info(
            "=== Replay %s: %s → %s ===", run_id, time_start, time_end
        )

        # 1. Ground truth
        refs = await get_historical_events(
            session,
            time_start=time_start,
            time_end=time_end,
            bbox=bbox,
            limit=10_000,
        )
        logger.info("  Reference events: %d", len(refs))

        # 2. Observations
        obs_orm = await get_observations(
            session,
            time_start=time_start,
            time_end=time_end,
            bbox=bbox,
            limit=50_000,
        )
        logger.info("  Observations: %d", len(obs_orm))

        obs_schemas = _orm_to_schemas(obs_orm)

        # 3. Run rules engine
        pipeline = RulesPipeline()
        ctx = RuleContext(current_observations=obs_schemas)
        rule_matches = pipeline.engine.evaluate(ctx)
        rule_events = pipeline.engine.matches_to_candidate_events(rule_matches)

        # 4. Also load DB-stored candidate events
        db_cands = await get_candidate_events(
            session, time_start=time_start, time_end=time_end, limit=5000
        )

        all_cands: list[dict] = []
        for ce in rule_events:
            all_cands.append(ce.model_dump(mode="json"))
        for ce in db_cands:
            all_cands.append(_orm_candidate_to_dict(ce))

        logger.info("  Candidate events: %d", len(all_cands))

        # 5. Match & score
        ref_dicts = _refs_to_dicts(refs)
        metrics = self._compute_metrics(
            run_id, time_start, time_end, ref_dicts, all_cands
        )

        logger.info("  Detection rate: %.2f%%", metrics.detection_rate * 100)
        logger.info("  Precision:      %.2f%%", metrics.precision * 100)
        logger.info("  F1:             %.3f", metrics.f1_score)
        return metrics

    # ------------------------------------------------------------------
    # Metrics computation
    # ------------------------------------------------------------------

    def _compute_metrics(
        self,
        run_id: str,
        t0: datetime,
        t1: datetime,
        references: list[dict],
        candidates: list[dict],
    ) -> EvaluationMetrics:
        metrics = EvaluationMetrics(
            run_id=run_id,
            timestamp=datetime.now(timezone.utc).isoformat(),
            time_range_start=t0.isoformat(),
            time_range_end=t1.isoformat(),
            total_reference_events=len(references),
            total_candidate_events=len(candidates),
        )

        ref_matched: set[int] = set()
        cand_matched: set[int] = set()
        match_results: list[MatchResult] = []
        delays: list[float] = []

        for r_idx, ref in enumerate(references):
            best_q, best_c, best_idx = 0.0, None, -1

            ref_lat = ref.get("lat", 0)
            ref_lon = ref.get("lon", 0)
            ref_time = _parse_dt(ref.get("datetime"))
            if ref_time is None:
                continue

            for c_idx, cand in enumerate(candidates):
                if c_idx in cand_matched:
                    continue
                cl, clo = cand.get("lat"), cand.get("lon")
                if cl is None or clo is None:
                    continue

                dist = haversine(ref_lat, ref_lon, cl, clo)
                if dist > self.match_radius:
                    continue

                ct = _parse_dt(cand.get("time_window_start"))
                dt_h = abs((ref_time - ct).total_seconds()) / 3600 if ct else 999
                if dt_h > self.match_time:
                    continue

                q = 0.5 * (1 - dist / self.match_radius) + 0.5 * (
                    1 - dt_h / self.match_time
                )
                if q > best_q:
                    best_q, best_c, best_idx = q, cand, c_idx

            if best_c is not None and best_q > 0:
                ref_matched.add(r_idx)
                cand_matched.add(best_idx)

                ct = _parse_dt(best_c.get("time_window_start"))
                delay_h = abs((ct - ref_time).total_seconds()) / 3600 if ct else 0
                delays.append(delay_h)

                match_results.append(
                    MatchResult(
                        candidate_event=best_c,
                        reference_event=ref,
                        distance_km=round(
                            haversine(
                                ref_lat, ref_lon,
                                best_c.get("lat", 0), best_c.get("lon", 0),
                            ),
                            2,
                        ),
                        time_delta_hours=round(delay_h, 2),
                        match_quality=round(best_q, 4),
                    )
                )

        tp = len(ref_matched)
        fp = len(candidates) - len(cand_matched)
        fn = len(references) - len(ref_matched)

        metrics.true_positives = tp
        metrics.false_positives = fp
        metrics.false_negatives = fn
        metrics.detection_rate = tp / (tp + fn) if (tp + fn) else 0
        metrics.precision = tp / (tp + fp) if (tp + fp) else 0
        metrics.false_positive_rate = fp / len(candidates) if candidates else 0
        metrics.f1_score = (
            2 * tp / (2 * tp + fp + fn) if (2 * tp + fp + fn) else 0
        )

        if delays:
            metrics.mean_detection_delay_hours = round(float(np.mean(delays)), 2)
            metrics.median_detection_delay_hours = round(
                float(np.median(delays)), 2
            )

        metrics.confidence_calibration = _calibration(candidates, cand_matched)

        for tier in ("flash", "priority", "routine"):
            tc = [c for c in candidates if c.get("alert_tier") == tier]
            tm = [
                c
                for i, c in enumerate(candidates)
                if c.get("alert_tier") == tier and i in cand_matched
            ]
            metrics.by_tier[tier] = {
                "total": len(tc),
                "true_positives": len(tm),
                "precision": len(tm) / len(tc) if tc else 0,
            }

        metrics.matches = [asdict(m) for m in match_results[:100]]
        return metrics


# ======================================================================
# Helpers
# ======================================================================


def _parse_dt(val) -> datetime | None:
    if val is None:
        return None
    if isinstance(val, datetime):
        return val
    try:
        return datetime.fromisoformat(str(val).replace("Z", "+00:00"))
    except (ValueError, TypeError):
        return None


def _calibration(
    candidates: list[dict], matched: set[int], n_bins: int = 10
) -> dict:
    bins: dict[str, dict] = {}
    for i, c in enumerate(candidates):
        conf = c.get("confidence_score", 0) or 0
        b = min(int(conf * n_bins), n_bins - 1)
        key = f"{b / n_bins:.1f}-{(b + 1) / n_bins:.1f}"
        bins.setdefault(key, {"total": 0, "correct": 0})
        bins[key]["total"] += 1
        if i in matched:
            bins[key]["correct"] += 1

    return {
        k: {
            "predicted_confidence": float(k.split("-")[0]) + 0.05,
            "actual_accuracy": d["correct"] / d["total"] if d["total"] else 0,
            "count": d["total"],
        }
        for k, d in bins.items()
    }


def _refs_to_dicts(refs) -> list[dict]:
    results: list[dict] = []
    for ref in refs:
        try:
            lat = lon = None
            if hasattr(ref, "location") and ref.location is not None:
                try:
                    from geoalchemy2.shape import to_shape
                    pt = to_shape(ref.location)
                    lat, lon = pt.y, pt.x
                except Exception:
                    pass
            meta = getattr(ref, "metadata_", None) or {}
            if lat is None:
                lat = meta.get("lat")
                lon = meta.get("lon")

            results.append(
                {
                    "reference_event_id": str(ref.reference_event_id),
                    "event_label": ref.event_label,
                    "datetime": ref.datetime_.isoformat()
                    if hasattr(ref, "datetime_")
                    else None,
                    "lat": lat,
                    "lon": lon,
                    "event_class": ref.event_class,
                    "certainty_grade": ref.certainty_grade,
                }
            )
        except Exception:
            continue
    return results


def _orm_candidate_to_dict(ce) -> dict:
    lat = lon = None
    try:
        if hasattr(ce, "location_estimate") and ce.location_estimate is not None:
            from geoalchemy2.shape import to_shape
            pt = to_shape(ce.location_estimate)
            lat, lon = pt.y, pt.x
    except Exception:
        pass

    return {
        "lat": lat,
        "lon": lon,
        "time_window_start": ce.time_window_start.isoformat()
        if ce.time_window_start
        else None,
        "confidence_score": ce.confidence_score,
        "alert_tier": ce.alert_tier,
        "event_type_candidate": ce.event_type_candidate,
    }


def _orm_to_schemas(rows: list) -> list[ObservationRead]:
    result: list[ObservationRead] = []
    for obj in rows:
        try:
            result.append(
                ObservationRead(
                    observation_id=obj.observation_id,
                    source_type=obj.source_type,
                    source_name=obj.source_name,
                    timestamp_start=obj.timestamp_start,
                    timestamp_end=obj.timestamp_end,
                    lat=obj.lat,
                    lon=obj.lon,
                    altitude_m=obj.altitude_m,
                    raw_payload_ref=obj.raw_payload_ref,
                    signal_summary=obj.signal_summary,
                    confidence_raw=obj.confidence_raw,
                    metadata=obj.metadata_,
                    sweep_id=obj.sweep_id,
                    ingested_at=obj.ingested_at,
                )
            )
        except Exception:
            pass
    return result

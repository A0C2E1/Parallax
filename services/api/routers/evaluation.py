"""Evaluation endpoints — replay metrics, history, and on-demand runs."""

from __future__ import annotations

import json
import logging
import os
from pathlib import Path

from fastapi import APIRouter, BackgroundTasks, HTTPException, Query
from pydantic import BaseModel

logger = logging.getLogger(__name__)
router = APIRouter(prefix="/api/v1/evaluation", tags=["evaluation"])

_EVAL_DIR = Path(os.environ.get("EVAL_DIR", "docs/evaluation"))


class EvalSummary(BaseModel):
    run_id: str
    timestamp: str | None = None
    time_range_start: str | None = None
    time_range_end: str | None = None
    detection_rate: float = 0
    precision: float = 0
    f1_score: float = 0
    false_positive_rate: float = 0
    total_reference_events: int = 0
    total_candidate_events: int = 0


class TriggerRequest(BaseModel):
    start: str
    end: str
    bbox: str | None = None
    match_radius: float = 50.0
    match_time: float = 24.0


class TriggerResponse(BaseModel):
    status: str
    run_id: str | None = None


@router.get("/latest", summary="Latest evaluation metrics",
            description="Most recent replay evaluation: detection rate, precision, F1, false positive rate.",
            responses={404: {"description": "No evaluations found"}})
async def latest_evaluation():
    metrics = _load_latest()
    if metrics is None:
        raise HTTPException(404, "No evaluations found")
    return metrics


@router.get("/history", response_model=list[EvalSummary],
            summary="Evaluation history",
            description="Past evaluation runs with detection rate, precision, F1, sorted by date descending.")
async def evaluation_history():
    runs = []
    if _EVAL_DIR.exists():
        for p in sorted(_EVAL_DIR.glob("*_metrics.json"), reverse=True):
            try:
                with open(p) as f:
                    data = json.load(f)
                runs.append(EvalSummary(**{k: data.get(k) for k in EvalSummary.model_fields}))
            except Exception:
                continue
    return runs[:50]


@router.get("/{run_id}", summary="Get evaluation run",
            responses={404: {"description": "Evaluation not found"}})
async def get_evaluation(run_id: str):
    path = _EVAL_DIR / f"{run_id}_metrics.json"
    if not path.exists():
        raise HTTPException(404, f"Evaluation {run_id} not found")
    with open(path) as f:
        return json.load(f)


@router.post("/run", response_model=TriggerResponse, status_code=202,
             summary="Trigger evaluation",
             description="Run a replay evaluation comparing candidate events to historical ground truth. Runs in background.")
async def trigger_evaluation(body: TriggerRequest, bg: BackgroundTasks):
    bg.add_task(_run_eval, body)
    return TriggerResponse(status="running")


async def _run_eval(body: TriggerRequest) -> None:
    try:
        from datetime import datetime, timezone
        from services.db.engine import async_session_factory
        from services.replay.evaluator import ReplayEvaluator

        t0 = datetime.fromisoformat(body.start).replace(tzinfo=timezone.utc)
        t1 = datetime.fromisoformat(body.end).replace(tzinfo=timezone.utc)
        bbox = tuple(float(x) for x in body.bbox.split(",")) if body.bbox else None

        ev = ReplayEvaluator(match_radius_km=body.match_radius, match_time_hours=body.match_time)

        async with async_session_factory() as session:
            metrics = await ev.evaluate(session, t0, t1, bbox)

        from dataclasses import asdict
        _EVAL_DIR.mkdir(parents=True, exist_ok=True)
        with open(_EVAL_DIR / f"{metrics.run_id}_metrics.json", "w") as f:
            json.dump(asdict(metrics), f, indent=2, default=str)

    except Exception as exc:
        logger.error("Background evaluation failed: %s", exc, exc_info=True)


def _load_latest() -> dict | None:
    if not _EVAL_DIR.exists():
        return None
    files = sorted(_EVAL_DIR.glob("*_metrics.json"), reverse=True)
    if not files:
        return None
    with open(files[0]) as f:
        return json.load(f)


# ======================================================================
# Performance tracking endpoints
# ======================================================================

def _get_tracker():
    from services.replay.performance_tracker import PerformanceTracker
    return PerformanceTracker(tracking_dir=str(_EVAL_DIR))


@router.get("/performance/history", summary="Performance history",
            description="Detection metrics over time, optionally filtered by model version.")
async def performance_history(model_version: str | None = Query(None, description="Filter by model version")):
    return _get_tracker().get_history(model_version)


@router.get("/performance/trend", summary="Performance trend",
            description="Single metric trend across recent evaluation runs.")
async def performance_trend(
    metric: str = Query("f1_score", description="Metric name: f1_score, detection_rate, precision, false_positive_rate"),
    last_n: int = Query(10, ge=1, le=100, description="Number of recent runs"),
):
    return _get_tracker().get_trend(metric=metric, last_n=last_n)


@router.get("/performance/compare", summary="Compare model versions",
            description="Side-by-side comparison of detection metrics between two model versions.")
async def performance_compare(
    a: str = Query(..., description="First model version (e.g. v0.1)"),
    b: str = Query(..., description="Second model version (e.g. v0.2)"),
):
    """Compare two model versions."""
    return _get_tracker().compare_versions(a, b)

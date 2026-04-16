"""CSI intelligence endpoints — real-time CSI status, history, and baselines."""

from __future__ import annotations

import logging
import os
import time

import httpx
from fastapi import APIRouter, HTTPException, Query, Request

logger = logging.getLogger(__name__)
router = APIRouter(prefix="/api/v1/csi", tags=["csi"])

_INFERENCE_URL = os.environ.get("INFERENCE_URL", "http://10.0.20.4:8501")

# In-memory cache (updated by the inference service or polling)
_csi_status: dict[str, dict] = {}
_csi_history: dict[str, list[dict]] = {}  # node_id → recent scores
_HISTORY_MAX = 360  # ~60 min at 10s intervals


@router.get("/status", summary="CSI intelligence status",
            description="Current WiFi CSI intelligence scores for all ESP32-S3 nodes: presence probability, "
                        "motion anomaly detection, and environment fingerprint state. Reads from the "
                        "in-process pipeline first, falls back to cache or remote inference service.")
async def csi_status(request: Request):
    # In-process pipeline (set on app.state during lifespan)
    try:
        pipeline = getattr(request.app.state, "csi_pipeline", None)
        if pipeline is not None:
            live = pipeline.get_latest_scores()
            if live:
                return {"nodes": live, "cached": False, "node_count": len(live)}
    except Exception:
        pass

    # Fallback to module-level cache (populated by update_node_status)
    if _csi_status:
        return {"nodes": _csi_status, "cached": True, "node_count": len(_csi_status)}

    # Last resort: proxy to inference service
    try:
        async with httpx.AsyncClient(timeout=5.0) as client:
            resp = await client.get(f"{_INFERENCE_URL}/csi/status")
            if resp.status_code == 200:
                return resp.json()
    except Exception:
        pass

    return {"nodes": {}, "cached": True, "node_count": 0}


@router.get("/history/{node_id}", summary="CSI score history",
            description="Time-series CSI scores for a specific node. Up to 60 min of 10s-interval data.")
async def csi_history(
    node_id: str,
    minutes: int = Query(60, ge=1, le=360, description="Minutes of history to return"),
):
    history = _csi_history.get(node_id, [])
    cutoff = time.time() - minutes * 60
    recent = [h for h in history if h.get("timestamp", 0) > cutoff]
    return {"node_id": node_id, "history": recent, "count": len(recent)}


@router.get("/baseline/{node_id}", summary="Get CSI baseline",
            description="Current environment fingerprint baseline vector for a node.",
            responses={404: {"description": "No baseline for this node"}})
async def csi_baseline(node_id: str):
    from pathlib import Path
    import numpy as np

    models_dir = Path(os.environ.get("MODELS_DIR", "models/csi"))
    version = os.environ.get("MODEL_VERSION", "v0.1")
    bl_path = models_dir / f"csi_fingerprint_{node_id}_{version}_baseline.npy"

    if not bl_path.exists():
        raise HTTPException(404, f"No baseline for node {node_id}")

    baseline = np.load(bl_path)
    return {
        "node_id": node_id,
        "baseline": baseline.tolist(),
        "length": len(baseline),
        "version": version,
    }


@router.post("/baseline/{node_id}/reset", summary="Reset CSI baseline",
             description="Delete the current baseline for a node. The next N CSI frames will establish a new baseline.")
async def reset_baseline(node_id: str):
    from pathlib import Path

    models_dir = Path(os.environ.get("MODELS_DIR", "models/csi"))
    version = os.environ.get("MODEL_VERSION", "v0.1")
    bl_path = models_dir / f"csi_fingerprint_{node_id}_{version}_baseline.npy"

    if bl_path.exists():
        bl_path.unlink()
        logger.info("Reset baseline for %s", node_id)

    return {"node_id": node_id, "status": "reset", "message": "Next frames will establish new baseline"}


def update_node_status(node_id: str, scores: dict) -> None:
    """Called by the CSI scorer / consumer to update cached status."""
    import time as _time

    scores["timestamp"] = _time.time()
    _csi_status[node_id] = scores

    history = _csi_history.setdefault(node_id, [])
    history.append(scores)
    if len(history) > _HISTORY_MAX:
        _csi_history[node_id] = history[-_HISTORY_MAX:]

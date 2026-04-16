"""Inference scoring service — runs on nexus-ai (Hailo-8).

Lightweight FastAPI application that accepts observation batches and
returns anomaly scores.  Designed to be called by the sweep runner on
nexus-master or the main API on nexus-admin.

Run as::

    python -m services.inference.server
    # or
    uvicorn services.inference.server:app --host 0.0.0.0 --port 8501
"""

from __future__ import annotations

import logging
import os
import time
from contextlib import asynccontextmanager

from fastapi import FastAPI, HTTPException
from pydantic import BaseModel

from services.inference.scorer import AnomalyScorer
from services.shared.schemas import ObservationRead

logger = logging.getLogger("inference_server")


# ======================================================================
# Request / response models
# ======================================================================


class ScoreRequest(BaseModel):
    observations: list[dict]


class ScoreResponse(BaseModel):
    scores: list[dict]
    latency_ms: float
    model_version: str
    observations_scored: int


class BatchScoreRequest(BaseModel):
    observations: list[dict]
    threshold: float = 0.6


class BatchScoreResponse(BaseModel):
    anomalies: list[dict]
    total_scored: int
    anomaly_count: int
    latency_ms: float
    model_version: str


class ModelInfo(BaseModel):
    version: str
    models_loaded: dict
    feature_count: int


# ======================================================================
# Application
# ======================================================================

_scorer: AnomalyScorer | None = None


@asynccontextmanager
async def lifespan(app: FastAPI):
    global _scorer

    logging.basicConfig(
        level=os.environ.get("LOG_LEVEL", "INFO"),
        format="%(asctime)s [%(name)s] %(levelname)s: %(message)s",
        datefmt="%Y-%m-%d %H:%M:%S",
    )

    models_dir = os.environ.get("MODELS_DIR", "models/anomaly")
    version = os.environ.get("MODEL_VERSION", "v0.1")

    logger.info("Loading models from %s (version %s) …", models_dir, version)
    _scorer = AnomalyScorer(models_dir=models_dir, version=version)
    _scorer.load_models()
    logger.info("Inference service ready")

    yield

    logger.info("Inference service shutting down")


app = FastAPI(
    title="Orbital SIGINT Inference Service",
    version="0.1.0",
    description="Anomaly detection scoring API. Runs on nexus-ai (Hailo-8).",
    lifespan=lifespan,
)


# ======================================================================
# Endpoints
# ======================================================================


@app.get("/health")
async def health():
    """Health probe for K8s readiness/liveness."""
    return {
        "status": "healthy" if _scorer and _scorer._loaded else "loading",
        "models_loaded": _scorer._loaded if _scorer else False,
    }


@app.get("/info", response_model=ModelInfo)
async def model_info():
    """Return loaded model inventory and feature dimensions."""
    if not _scorer:
        raise HTTPException(503, "Scorer not initialised")

    return ModelInfo(
        version=_scorer.version,
        models_loaded={
            "isolation_forest": _scorer._if_model is not None,
            "ocsvm_sources": list(_scorer._ocsvm.keys()),
            "autoencoder": _scorer._autoencoder is not None,
            "onnx_sessions": list(_scorer._onnx_sessions.keys()),
        },
        feature_count=_scorer.extractor.GLOBAL_VECTOR_LENGTH,
    )


@app.post("/score", response_model=ScoreResponse)
async def score_observations(request: ScoreRequest):
    """Score a list of observations for anomalies."""
    if not _scorer or not _scorer._loaded:
        raise HTTPException(503, "Models not loaded")

    t0 = time.monotonic()

    obs_list = _parse_observations(request.observations)
    if not obs_list:
        raise HTTPException(400, "No valid observations in request")

    scores = _scorer.score_batch(obs_list)
    latency = (time.monotonic() - t0) * 1000

    return ScoreResponse(
        scores=scores,
        latency_ms=round(latency, 2),
        model_version=_scorer.version,
        observations_scored=len(obs_list),
    )


@app.post("/score/anomalies", response_model=BatchScoreResponse)
async def score_anomalies_only(request: BatchScoreRequest):
    """Score observations and return only those above the threshold."""
    if not _scorer or not _scorer._loaded:
        raise HTTPException(503, "Models not loaded")

    t0 = time.monotonic()

    obs_list = _parse_observations(request.observations)
    scores = _scorer.score_batch(obs_list)

    anomalies = [
        {"observation": obs.model_dump(mode="json"), "score": info}
        for obs, info in zip(obs_list, scores)
        if info["combined_score"] >= request.threshold
    ]

    latency = (time.monotonic() - t0) * 1000

    return BatchScoreResponse(
        anomalies=anomalies,
        total_scored=len(obs_list),
        anomaly_count=len(anomalies),
        latency_ms=round(latency, 2),
        model_version=_scorer.version,
    )


# ======================================================================
# Helpers
# ======================================================================


def _parse_observations(raw: list[dict]) -> list[ObservationRead]:
    """Best-effort parse of observation dicts."""
    result: list[ObservationRead] = []
    for d in raw:
        try:
            result.append(ObservationRead.model_validate(d))
        except Exception as exc:
            logger.debug("Skipping invalid observation: %s", exc)
    return result


# ======================================================================
# Entry point
# ======================================================================


def main() -> None:
    import uvicorn

    host = os.environ.get("INFERENCE_HOST", "0.0.0.0")
    port = int(os.environ.get("INFERENCE_PORT", "8501"))
    uvicorn.run(app, host=host, port=port)


if __name__ == "__main__":
    main()

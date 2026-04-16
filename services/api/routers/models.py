"""Model registry and inference health endpoints."""

from __future__ import annotations

import logging
import os

import httpx
from fastapi import APIRouter, HTTPException
from pydantic import BaseModel

from services.inference.registry import ModelRegistry

logger = logging.getLogger(__name__)
router = APIRouter(prefix="/api/v1/models", tags=["models"])

_INFERENCE_URL = os.environ.get("INFERENCE_URL", "http://10.0.20.4:8501")
_registry: ModelRegistry | None = None


def _get_registry() -> ModelRegistry:
    global _registry
    if _registry is None:
        models_dir = os.environ.get("MODELS_DIR", "models/anomaly")
        _registry = ModelRegistry(models_dir)
    return _registry


# ---- Response models ----


class ModelEntry(BaseModel):
    model_id: str
    registered_at: str | None = None
    status: str = "trained"
    metadata: dict = {}
    evaluations: list[dict] = []


class StatusUpdate(BaseModel):
    status: str


class InferenceHealth(BaseModel):
    status: str
    models_loaded: bool = False
    latency_ms: float | None = None
    detail: dict = {}


# ---- Endpoints ----


@router.get("/", response_model=list[ModelEntry],
            summary="List all models",
            description="All registered ML models (trained, deployed, retired) with evaluation history.")
async def list_models() -> list[ModelEntry]:
    return [ModelEntry(**e) for e in _get_registry().get_all()]


@router.get("/active", response_model=list[ModelEntry],
            summary="List active models",
            description="Only models with status 'deployed' — currently serving inference requests.")
async def list_active_models() -> list[ModelEntry]:
    return [ModelEntry(**e) for e in _get_registry().get_active_models()]


@router.get("/inference/health", response_model=InferenceHealth,
            summary="Inference service health",
            description="Proxy health check to the ML inference service on nexus-ai. Returns latency and model load status.")
async def inference_health() -> InferenceHealth:
    import time

    t0 = time.monotonic()
    try:
        async with httpx.AsyncClient(timeout=5.0) as client:
            resp = await client.get(f"{_INFERENCE_URL}/health")
            resp.raise_for_status()
            data = resp.json()

        latency = (time.monotonic() - t0) * 1000
        return InferenceHealth(
            status=data.get("status", "unknown"),
            models_loaded=data.get("models_loaded", False),
            latency_ms=round(latency, 2),
            detail=data,
        )
    except httpx.ConnectError:
        return InferenceHealth(status="unreachable")
    except Exception as exc:
        return InferenceHealth(status="error", detail={"error": str(exc)})


@router.get("/{model_id}", response_model=ModelEntry,
            summary="Get model by ID",
            responses={404: {"description": "Model not found"}})
async def get_model(model_id: str) -> ModelEntry:
    entry = _get_registry().get_model(model_id)
    if entry is None:
        raise HTTPException(404, f"Model '{model_id}' not found")
    return ModelEntry(**entry)


@router.post("/{model_id}/deploy", response_model=ModelEntry,
             summary="Deploy model",
             description="Transition model status to 'deployed'. The inference service will pick up the new active model.",
             responses={404: {"description": "Model not found"}})
async def deploy_model(model_id: str) -> ModelEntry:
    registry = _get_registry()
    if not registry.set_status(model_id, "deployed"):
        raise HTTPException(404, f"Model '{model_id}' not found")
    return ModelEntry(**registry.get_model(model_id))


@router.post("/{model_id}/retire", response_model=ModelEntry,
             summary="Retire model",
             description="Transition model status to 'retired'. Removes from active inference rotation.",
             responses={404: {"description": "Model not found"}})
async def retire_model(model_id: str) -> ModelEntry:
    registry = _get_registry()
    if not registry.set_status(model_id, "retired"):
        raise HTTPException(404, f"Model '{model_id}' not found")
    return ModelEntry(**registry.get_model(model_id))

"""Integration tests for the inference scoring service."""

from __future__ import annotations

import os
from datetime import datetime, timezone
from uuid import uuid4

import pytest


@pytest.fixture
def inference_client():
    """Create an httpx test client for the inference FastAPI app."""
    import httpx

    # Set models dir to a temp empty dir so scorer loads gracefully
    os.environ.setdefault("MODELS_DIR", "models/anomaly")
    os.environ.setdefault("MODEL_VERSION", "v0.1")

    from services.inference.server import app

    with httpx.Client(
        transport=httpx.ASGITransport(app=app),
        base_url="http://testserver",
    ) as client:
        yield client


@pytest.mark.integration
class TestInferenceHealth:
    def test_health(self, inference_client):
        resp = inference_client.get("/health")
        assert resp.status_code == 200
        body = resp.json()
        assert "status" in body


@pytest.mark.integration
class TestInferenceInfo:
    def test_info(self, inference_client):
        resp = inference_client.get("/info")
        assert resp.status_code == 200
        body = resp.json()
        assert "version" in body
        assert "feature_count" in body
        assert body["feature_count"] > 0


@pytest.mark.integration
class TestInferenceScore:
    def test_score_empty(self, inference_client):
        resp = inference_client.post("/score", json={"observations": []})
        assert resp.status_code == 400

    def test_score_valid(self, inference_client):
        obs = [
            {
                "observation_id": str(uuid4()),
                "source_type": "api_acled",
                "source_name": "acled",
                "timestamp_start": "2024-06-15T12:00:00Z",
                "lat": 50.45,
                "lon": 30.52,
                "confidence_raw": 0.8,
                "signal_summary": {"fatalities": 5, "event_type": "Battles"},
                "ingested_at": "2024-06-15T12:01:00Z",
            },
            {
                "observation_id": str(uuid4()),
                "source_type": "api_firms",
                "source_name": "firms",
                "timestamp_start": "2024-06-15T12:05:00Z",
                "lat": 50.46,
                "lon": 30.53,
                "confidence_raw": 0.6,
                "signal_summary": {"fire_radiative_power_MW": 50.0},
                "ingested_at": "2024-06-15T12:06:00Z",
            },
            {
                "observation_id": str(uuid4()),
                "source_type": "api_gdelt",
                "source_name": "gdelt",
                "timestamp_start": "2024-06-15T12:10:00Z",
                "lat": 50.44,
                "lon": 30.51,
                "confidence_raw": 0.75,
                "signal_summary": {"domain": "reuters.com"},
                "ingested_at": "2024-06-15T12:11:00Z",
            },
        ]

        resp = inference_client.post("/score", json={"observations": obs})
        assert resp.status_code == 200
        body = resp.json()
        assert body["observations_scored"] == 3
        assert len(body["scores"]) == 3
        assert body["latency_ms"] >= 0

        for score in body["scores"]:
            assert "combined_score" in score
            assert "is_anomaly" in score
            assert 0.0 <= score["combined_score"] <= 1.0

    def test_score_anomalies_only(self, inference_client):
        obs = [
            {
                "observation_id": str(uuid4()),
                "source_type": "api_acled",
                "source_name": "acled",
                "timestamp_start": "2024-06-15T12:00:00Z",
                "lat": 50.45,
                "lon": 30.52,
                "confidence_raw": 0.9,
                "signal_summary": {},
                "ingested_at": "2024-06-15T12:01:00Z",
            },
        ]

        resp = inference_client.post(
            "/score/anomalies",
            json={"observations": obs, "threshold": 0.6},
        )
        assert resp.status_code == 200
        body = resp.json()
        assert body["total_scored"] == 1
        assert isinstance(body["anomalies"], list)

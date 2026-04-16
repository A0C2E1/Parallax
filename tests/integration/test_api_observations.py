"""Integration tests for the observations API endpoints."""

from __future__ import annotations

from datetime import datetime, timezone

import pytest
import httpx

from services.shared.schemas import SourceType


@pytest.mark.asyncio
async def test_list_observations(api_client: httpx.AsyncClient):
    """GET /api/v1/observations/ returns a list (empty for now)."""
    resp = await api_client.get("/api/v1/observations/")
    assert resp.status_code == 200
    assert isinstance(resp.json(), list)


@pytest.mark.asyncio
async def test_create_observation(api_client: httpx.AsyncClient):
    """POST /api/v1/observations/ with valid body returns 201."""
    body = {
        "source_type": "api_acled",
        "source_name": "acled",
        "timestamp_start": "2024-02-15T08:30:00Z",
        "lat": 50.4501,
        "lon": 30.5234,
        "confidence_raw": 0.85,
        "metadata": {"event_type": "Explosions/Remote violence"},
    }
    resp = await api_client.post("/api/v1/observations/", json=body)
    assert resp.status_code == 201
    data = resp.json()
    assert "observation_id" in data
    assert "ingested_at" in data
    assert data["source_type"] == "api_acled"


@pytest.mark.asyncio
async def test_create_observation_invalid_confidence(api_client: httpx.AsyncClient):
    """POST with confidence_raw > 1.0 should return 422."""
    body = {
        "source_type": "api_acled",
        "source_name": "acled",
        "timestamp_start": "2024-02-15T08:30:00Z",
        "confidence_raw": 1.5,
    }
    resp = await api_client.post("/api/v1/observations/", json=body)
    assert resp.status_code == 422


@pytest.mark.asyncio
async def test_filter_by_source_type(api_client: httpx.AsyncClient):
    """GET with source_type query param is accepted."""
    resp = await api_client.get(
        "/api/v1/observations/",
        params={"source_type": "api_firms"},
    )
    assert resp.status_code == 200


@pytest.mark.asyncio
async def test_filter_by_bbox(api_client: httpx.AsyncClient):
    """GET with bounding box params is accepted."""
    resp = await api_client.get(
        "/api/v1/observations/",
        params={
            "min_lat": 49.0,
            "max_lat": 52.0,
            "min_lon": 29.0,
            "max_lon": 32.0,
        },
    )
    assert resp.status_code == 200

"""Integration tests for the health check endpoints."""

from __future__ import annotations

import pytest
import httpx


@pytest.mark.asyncio
async def test_root_health(api_client: httpx.AsyncClient):
    """GET /health returns 200 with system status."""
    resp = await api_client.get("/health")
    assert resp.status_code == 200
    body = resp.json()
    assert "status" in body
    assert "timestamp" in body
    assert "database" in body
    assert "redis" in body


@pytest.mark.asyncio
async def test_health_v1(api_client: httpx.AsyncClient):
    """GET /api/v1/health/ returns 200 with system status."""
    resp = await api_client.get("/api/v1/health/")
    assert resp.status_code == 200
    body = resp.json()
    assert body["status"] in ("healthy", "degraded")


@pytest.mark.asyncio
async def test_db_health(api_client: httpx.AsyncClient):
    """GET /api/v1/health/db returns component health with latency."""
    resp = await api_client.get("/api/v1/health/db")
    assert resp.status_code == 200
    body = resp.json()
    assert "status" in body
    assert "latency_ms" in body


@pytest.mark.asyncio
async def test_redis_health(api_client: httpx.AsyncClient):
    """GET /api/v1/health/redis returns component health."""
    resp = await api_client.get("/api/v1/health/redis")
    assert resp.status_code == 200
    body = resp.json()
    assert "status" in body

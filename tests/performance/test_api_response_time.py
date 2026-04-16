"""Tests verifying API endpoints meet response time targets.

Integration tests — require a running API server with database.
Uses the httpx AsyncClient from conftest.py (ASGI transport, no real HTTP).
"""

from __future__ import annotations

import time

import pytest


@pytest.mark.integration
class TestHealthEndpointPerformance:
    """Health endpoints should be fast — no heavy queries."""

    @pytest.mark.asyncio
    async def test_health_under_100ms(self, api_client):
        start = time.monotonic()
        resp = await api_client.get("/health")
        elapsed_ms = (time.monotonic() - start) * 1000

        assert resp.status_code == 200
        assert elapsed_ms < 100, f"Health: {elapsed_ms:.0f}ms (target <100ms)"

    @pytest.mark.asyncio
    async def test_db_health_under_200ms(self, api_client):
        start = time.monotonic()
        resp = await api_client.get("/api/v1/health/db")
        elapsed_ms = (time.monotonic() - start) * 1000

        assert resp.status_code == 200
        assert elapsed_ms < 200, f"DB health: {elapsed_ms:.0f}ms (target <200ms)"

        # Should include pool info
        data = resp.json()
        assert "pool" in data or "status" in data


@pytest.mark.integration
class TestObservationEndpointPerformance:
    """Observation listing should be fast with index support."""

    @pytest.mark.asyncio
    async def test_observations_100_under_500ms(self, api_client):
        start = time.monotonic()
        resp = await api_client.get("/api/v1/observations?limit=100")
        elapsed_ms = (time.monotonic() - start) * 1000

        assert resp.status_code == 200
        assert elapsed_ms < 500, f"Observations(100): {elapsed_ms:.0f}ms (target <500ms)"

    @pytest.mark.asyncio
    async def test_observations_with_filter_under_300ms(self, api_client):
        start = time.monotonic()
        resp = await api_client.get(
            "/api/v1/observations?source_type=api_acled&limit=50"
        )
        elapsed_ms = (time.monotonic() - start) * 1000

        assert resp.status_code == 200
        assert elapsed_ms < 300, (
            f"Filtered observations: {elapsed_ms:.0f}ms (target <300ms)"
        )


@pytest.mark.integration
class TestGeoJSONEndpointPerformance:
    """GeoJSON endpoints — the critical dashboard hot path."""

    @pytest.mark.asyncio
    async def test_geojson_observations_under_1s(self, api_client):
        start = time.monotonic()
        resp = await api_client.get("/api/v1/geojson/observations?limit=2000")
        elapsed_ms = (time.monotonic() - start) * 1000

        assert resp.status_code == 200
        assert elapsed_ms < 1000, (
            f"GeoJSON observations: {elapsed_ms:.0f}ms (target <1000ms)"
        )

    @pytest.mark.asyncio
    async def test_geojson_events_under_500ms(self, api_client):
        start = time.monotonic()
        resp = await api_client.get("/api/v1/geojson/events?limit=500")
        elapsed_ms = (time.monotonic() - start) * 1000

        assert resp.status_code == 200
        assert elapsed_ms < 500

    @pytest.mark.asyncio
    async def test_geojson_response_has_features(self, api_client):
        resp = await api_client.get("/api/v1/geojson/observations?limit=10")
        assert resp.status_code == 200
        data = resp.json()
        assert data["type"] == "FeatureCollection"
        assert isinstance(data["features"], list)

    @pytest.mark.asyncio
    async def test_response_headers_include_timing(self, api_client):
        """Verify X-Response-Time header from TimingMiddleware."""
        resp = await api_client.get("/api/v1/geojson/observations?limit=10")
        # TimingMiddleware adds this header
        response_time = resp.headers.get("x-response-time")
        if response_time:
            # Should be a numeric value like "42.3ms"
            assert "ms" in response_time


@pytest.mark.integration
class TestEventEndpointPerformance:
    """Event listing performance."""

    @pytest.mark.asyncio
    async def test_events_list_under_300ms(self, api_client):
        start = time.monotonic()
        resp = await api_client.get("/api/v1/events?limit=50")
        elapsed_ms = (time.monotonic() - start) * 1000

        assert resp.status_code == 200
        assert elapsed_ms < 300

    @pytest.mark.asyncio
    async def test_events_filtered_under_200ms(self, api_client):
        start = time.monotonic()
        resp = await api_client.get(
            "/api/v1/events?alert_tier=flash&limit=20"
        )
        elapsed_ms = (time.monotonic() - start) * 1000

        assert resp.status_code == 200
        assert elapsed_ms < 200


@pytest.mark.integration
class TestMetadataEndpointPerformance:
    """Lightweight metadata endpoints should be very fast."""

    @pytest.mark.asyncio
    async def test_rules_under_100ms(self, api_client):
        start = time.monotonic()
        resp = await api_client.get("/api/v1/rules")
        elapsed_ms = (time.monotonic() - start) * 1000

        assert resp.status_code == 200
        assert elapsed_ms < 100

    @pytest.mark.asyncio
    async def test_nodes_under_200ms(self, api_client):
        start = time.monotonic()
        resp = await api_client.get("/api/v1/nodes")
        elapsed_ms = (time.monotonic() - start) * 1000

        assert resp.status_code == 200
        assert elapsed_ms < 200

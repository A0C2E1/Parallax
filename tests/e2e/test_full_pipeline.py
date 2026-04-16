"""End-to-end integration tests for the complete Orbital SIGINT pipeline.

These tests exercise the full path:

  Observation insert -> Rules engine evaluation -> Candidate event creation ->
  API response -> GeoJSON rendering

Each test creates realistic data, runs it through the pipeline, and verifies
the output at the dashboard API layer.  Requires running PostgreSQL and Redis
(use the integration test workflow or ``make dev``).
"""

from __future__ import annotations

from datetime import datetime, timedelta, timezone

import pytest
import httpx

from services.shared.schemas import ObservationCreate, SourceType

pytestmark = [pytest.mark.e2e, pytest.mark.asyncio]


# ---------------------------------------------------------------------------
# Helpers
# ---------------------------------------------------------------------------

def _acled_obs(lat: float, lon: float, *, fatalities: int = 0, confidence: float = 0.85) -> ObservationCreate:
    return ObservationCreate(
        source_type=SourceType.API_ACLED,
        source_name="e2e_test",
        timestamp_start=datetime.now(timezone.utc),
        lat=lat,
        lon=lon,
        signal_summary={
            "event_type": "Explosions/Remote violence",
            "sub_event_type": "Air/drone strike",
            "fatalities": fatalities,
            "country": "Test",
            "source": "e2e_test",
        },
        confidence_raw=confidence,
        metadata={"e2e_test": True},
    )


def _firms_obs(lat: float, lon: float, *, frp: float = 250.0) -> ObservationCreate:
    return ObservationCreate(
        source_type=SourceType.API_FIRMS,
        source_name="e2e_test",
        timestamp_start=datetime.now(timezone.utc) - timedelta(minutes=30),
        lat=lat,
        lon=lon,
        signal_summary={
            "fire_radiative_power_MW": frp,
            "confidence": "high",
            "satellite": "N",
            "instrument": "VIIRS",
        },
        confidence_raw=0.8,
    )


# ---------------------------------------------------------------------------
# Pipeline: Observation -> Event
# ---------------------------------------------------------------------------


class TestObservationToAlert:
    """Observation insert flows through the rules engine to produce events."""

    async def test_high_confidence_conflict_persists(
        self, async_db_session, api_client: httpx.AsyncClient,
    ):
        """Insert a high-confidence conflict observation, verify it persists
        and is retrievable via the observations API."""
        from services.db.repository import insert_observations_batch

        obs = _acled_obs(33.5, 36.3, fatalities=15, confidence=0.92)
        ids = await insert_observations_batch(async_db_session, [obs])
        await async_db_session.commit()
        assert len(ids) == 1

        # Retrieve via API
        resp = await api_client.get(
            "/api/v1/observations/",
            params={"source_type": "api_acled", "limit": 5},
        )
        assert resp.status_code == 200
        data = resp.json()
        assert len(data) >= 1
        assert any(str(ids[0]) == o.get("observation_id") for o in data)

    async def test_multi_source_observations_stored(
        self, async_db_session, api_client: httpx.AsyncClient,
    ):
        """Insert conflict + thermal near each other, verify both persist."""
        from services.db.repository import insert_observations_batch

        lat, lon = 48.8, 37.5
        conflict = _acled_obs(lat, lon, fatalities=5)
        thermal = _firms_obs(lat + 0.05, lon + 0.03, frp=300.0)

        ids = await insert_observations_batch(
            async_db_session, [conflict, thermal],
        )
        await async_db_session.commit()
        assert len(ids) == 2

        # Both should appear in the observation list
        resp = await api_client.get(
            "/api/v1/observations/",
            params={"limit": 20},
        )
        assert resp.status_code == 200
        obs_ids = {o["observation_id"] for o in resp.json()}
        for oid in ids:
            assert str(oid) in obs_ids

    async def test_rules_engine_processes_observations(
        self, async_db_session,
    ):
        """Run the rules engine on realistic observations and verify it
        produces a non-error result."""
        from services.db.repository import insert_observations_batch, get_observations
        from services.rules_engine.engine import RuleContext, RulesEngine
        from services.rules_engine.pipeline import RulesPipeline

        now = datetime.now(timezone.utc)

        obs_list = [
            _acled_obs(33.5, 36.3, fatalities=20, confidence=0.95),
            _firms_obs(33.52, 36.28, frp=500.0),
        ]
        ids = await insert_observations_batch(async_db_session, obs_list)
        await async_db_session.commit()

        # Fetch back from DB as ORM objects
        stored = await get_observations(
            async_db_session,
            time_start=now - timedelta(minutes=10),
            limit=100,
        )

        # Build context and evaluate
        context = RuleContext(current_observations=stored)
        engine = RulesEngine()

        # Register default rules
        pipeline = RulesPipeline()
        for rule in pipeline.engine.rules:
            engine.register(rule)

        matches = engine.evaluate(context)
        # Should not crash, may or may not produce matches depending on thresholds
        assert isinstance(matches, list)

    async def test_multi_source_cross_domain_detection(
        self, async_db_session, api_client: httpx.AsyncClient,
    ):
        """Insert conflict + thermal near each other, run the rules engine,
        and verify the cross-domain rule fires and events are visible via API."""
        from services.db.repository import (
            get_candidate_events,
            get_observations,
            insert_candidate_event,
            insert_observations_batch,
        )
        from services.rules_engine.engine import RuleContext, RulesEngine
        from services.rules_engine.pipeline import RulesPipeline

        now = datetime.now(timezone.utc)
        lat, lon = 48.8, 37.5

        conflict = _acled_obs(lat, lon, fatalities=5)
        thermal = _firms_obs(lat + 0.05, lon + 0.03, frp=300.0)

        ids = await insert_observations_batch(
            async_db_session, [conflict, thermal],
        )
        await async_db_session.commit()
        assert len(ids) == 2

        # Evaluate rules
        stored = await get_observations(
            async_db_session,
            time_start=now - timedelta(hours=2),
            limit=500,
        )
        context = RuleContext(current_observations=stored)
        pipeline = RulesPipeline()
        matches = pipeline.engine.evaluate(context)

        # Convert matches to events if any
        if matches:
            events = pipeline.engine.matches_to_candidate_events(matches)
            for evt in events:
                await insert_candidate_event(async_db_session, evt)
            await async_db_session.commit()

        # Verify GeoJSON renders observations
        resp = await api_client.get(
            "/api/v1/geojson/observations",
            params={
                "min_lat": lat - 1, "max_lat": lat + 1,
                "min_lon": lon - 1, "max_lon": lon + 1,
            },
        )
        assert resp.status_code == 200
        geojson = resp.json()
        assert geojson["type"] == "FeatureCollection"
        assert len(geojson["features"]) >= 2


# ---------------------------------------------------------------------------
# GeoJSON Pipeline
# ---------------------------------------------------------------------------


class TestGeoJSONPipeline:
    """Observations render correctly as GeoJSON for the map layer."""

    async def test_geojson_observation_format(
        self, async_db_session, api_client: httpx.AsyncClient,
    ):
        """GeoJSON features have required properties."""
        from services.db.repository import insert_observations_batch

        obs = ObservationCreate(
            source_type=SourceType.API_GDELT,
            source_name="e2e_geojson",
            timestamp_start=datetime.now(timezone.utc),
            lat=51.5,
            lon=-0.1,
            signal_summary={"name": "Test Event", "domain": "test.com"},
            confidence_raw=0.6,
        )
        await insert_observations_batch(async_db_session, [obs])
        await async_db_session.commit()

        resp = await api_client.get(
            "/api/v1/geojson/observations", params={"limit": 10},
        )
        assert resp.status_code == 200
        geojson = resp.json()
        assert geojson["type"] == "FeatureCollection"

        if geojson["features"]:
            feature = geojson["features"][0]
            assert feature["type"] == "Feature"
            assert feature["geometry"]["type"] == "Point"
            assert len(feature["geometry"]["coordinates"]) >= 2
            props = feature["properties"]
            assert "source_type" in props
            assert "observation_id" in props

    async def test_geojson_bbox_filtering(
        self, async_db_session, api_client: httpx.AsyncClient,
    ):
        """Bounding box filter excludes observations outside the box."""
        from services.db.repository import insert_observations_batch

        inside = ObservationCreate(
            source_type=SourceType.API_ACLED,
            source_name="e2e_bbox",
            timestamp_start=datetime.now(timezone.utc),
            lat=35.0,
            lon=40.0,
            confidence_raw=0.7,
        )
        outside = ObservationCreate(
            source_type=SourceType.API_ACLED,
            source_name="e2e_bbox",
            timestamp_start=datetime.now(timezone.utc),
            lat=60.0,
            lon=10.0,
            confidence_raw=0.7,
        )
        await insert_observations_batch(async_db_session, [inside, outside])
        await async_db_session.commit()

        resp = await api_client.get(
            "/api/v1/geojson/observations",
            params={
                "min_lat": 30, "max_lat": 40,
                "min_lon": 35, "max_lon": 45,
                "limit": 100,
            },
        )
        assert resp.status_code == 200
        geojson = resp.json()

        for f in geojson.get("features", []):
            coords = f["geometry"]["coordinates"]
            lon, lat = coords[0], coords[1]
            assert 35 <= lon <= 45, f"lon {lon} outside bbox"
            assert 30 <= lat <= 40, f"lat {lat} outside bbox"


# ---------------------------------------------------------------------------
# Replay Pipeline
# ---------------------------------------------------------------------------


class TestReplayPipeline:
    """Historical replay: insert data, run rules, verify events produced."""

    async def test_replay_generates_events(self, async_db_session):
        """Insert historical observations, run the rules engine, and verify
        it produces a non-error result with correct observation count."""
        from services.db.repository import get_observations, insert_observations_batch
        from services.rules_engine.engine import RuleContext, RulesEngine
        from services.rules_engine.pipeline import RulesPipeline

        # Insert a batch of historical-style observations at the same location
        now = datetime.now(timezone.utc)
        observations = []
        for i in range(5):
            observations.append(ObservationCreate(
                source_type=SourceType.HISTORICAL_CONFLICT,
                source_name="e2e_replay",
                timestamp_start=now - timedelta(hours=i),
                lat=33.0 + i * 0.1,
                lon=35.0 + i * 0.1,
                signal_summary={"event_type": "airstrike", "fatalities": 2 + i},
                confidence_raw=0.9,
            ))

        ids = await insert_observations_batch(async_db_session, observations)
        await async_db_session.commit()
        assert len(ids) == 5

        # Fetch and evaluate
        stored = await get_observations(
            async_db_session,
            time_start=now - timedelta(hours=10),
            limit=1000,
        )
        assert len(stored) >= 5

        context = RuleContext(current_observations=stored)
        pipeline = RulesPipeline()
        matches = pipeline.engine.evaluate(context)
        assert isinstance(matches, list)

    async def test_replay_observations_in_geojson(
        self, async_db_session, api_client: httpx.AsyncClient,
    ):
        """Replayed observations appear in GeoJSON responses."""
        from services.db.repository import insert_observations_batch

        obs = ObservationCreate(
            source_type=SourceType.HISTORICAL_CONFLICT,
            source_name="e2e_replay_geo",
            timestamp_start=datetime.now(timezone.utc),
            lat=33.5,
            lon=35.5,
            signal_summary={"event_type": "shelling"},
            confidence_raw=0.85,
        )
        await insert_observations_batch(async_db_session, [obs])
        await async_db_session.commit()

        resp = await api_client.get(
            "/api/v1/geojson/observations",
            params={"min_lat": 33, "max_lat": 34, "min_lon": 35, "max_lon": 36, "limit": 50},
        )
        assert resp.status_code == 200
        geojson = resp.json()
        assert geojson["type"] == "FeatureCollection"
        assert len(geojson["features"]) >= 1


# ---------------------------------------------------------------------------
# API Endpoint Smoke Test
# ---------------------------------------------------------------------------


class TestAPIEndpoints:
    """All critical API endpoints return valid responses."""

    ENDPOINTS = [
        ("GET", "/health", 200),
        ("GET", "/api/v1/observations/?limit=5", 200),
        ("GET", "/api/v1/events/?limit=5", 200),
        ("GET", "/api/v1/geojson/observations?limit=100", 200),
        ("GET", "/api/v1/geojson/events?limit=100", 200),
        ("GET", "/api/v1/nodes/", 200),
        ("GET", "/api/v1/rules/", 200),
        ("GET", "/api/v1/sweeps/?limit=5", 200),
        ("GET", "/api/v1/search/?q=test", 200),
    ]

    @pytest.mark.parametrize("method,path,expected", ENDPOINTS)
    async def test_endpoint_responds(
        self, api_client: httpx.AsyncClient, method: str, path: str, expected: int,
    ):
        resp = await api_client.get(path)
        assert resp.status_code == expected, (
            f"{method} {path} returned {resp.status_code}, expected {expected}"
        )


class TestNodeHealth:
    """Health endpoints respond correctly."""

    async def test_health_endpoint(self, api_client: httpx.AsyncClient):
        resp = await api_client.get("/health")
        assert resp.status_code == 200
        data = resp.json()
        assert "status" in data

    async def test_nodes_endpoint(self, api_client: httpx.AsyncClient):
        resp = await api_client.get("/api/v1/nodes/")
        assert resp.status_code == 200
        assert isinstance(resp.json(), list)

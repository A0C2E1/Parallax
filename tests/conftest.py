"""Shared pytest fixtures for orbital-sigint test suite."""

from __future__ import annotations

import os
from datetime import datetime, timezone
from unittest.mock import AsyncMock
from uuid import uuid4

import httpx
import pytest
import pytest_asyncio
from sqlalchemy.ext.asyncio import AsyncSession, async_sessionmaker, create_async_engine

from services.shared.schemas import (
    AlertTier,
    CandidateEventCreate,
    CertaintyGrade,
    HistoricalReferenceEventCreate,
    ObservationCreate,
    SourceType,
)

# ---------------------------------------------------------------------------
# Database
# ---------------------------------------------------------------------------

TEST_DATABASE_URL = os.getenv(
    "DATABASE_URL",
    "postgresql+asyncpg://orbital:test@localhost:5432/orbital_sigint_test",
)

if TEST_DATABASE_URL.startswith("postgresql://"):
    TEST_DATABASE_URL = TEST_DATABASE_URL.replace("postgresql://", "postgresql+asyncpg://", 1)


@pytest_asyncio.fixture
async def async_db_session():
    """Async SQLAlchemy session connected to the test database.

    Each test gets its own transaction that is rolled back after the test,
    so tests never pollute each other.
    """
    engine = create_async_engine(TEST_DATABASE_URL, echo=False)
    session_factory = async_sessionmaker(engine, class_=AsyncSession, expire_on_commit=False)

    async with session_factory() as session:
        async with session.begin():
            yield session
            await session.rollback()

    await engine.dispose()


# ---------------------------------------------------------------------------
# Redis
# ---------------------------------------------------------------------------

@pytest.fixture
def redis_client():
    """Mock Redis client for unit tests.

    Returns an AsyncMock that supports ping(), publish(), get(), set().
    Integration tests should use a real Redis instance.
    """
    mock = AsyncMock()
    mock.ping.return_value = True
    mock.publish.return_value = 1
    mock.get.return_value = None
    mock.set.return_value = True
    return mock


# ---------------------------------------------------------------------------
# Sample data fixtures
# ---------------------------------------------------------------------------

@pytest.fixture
def sample_observation() -> ObservationCreate:
    """Plausible ACLED conflict event observation."""
    return ObservationCreate(
        source_type=SourceType.API_ACLED,
        source_name="acled",
        timestamp_start=datetime(2024, 2, 15, 8, 30, 0, tzinfo=timezone.utc),
        timestamp_end=datetime(2024, 2, 15, 8, 45, 0, tzinfo=timezone.utc),
        lat=50.4501,
        lon=30.5234,
        altitude_m=None,
        raw_payload_ref="s3://orbital-raw/acled/2024/02/15/event_12345.json",
        signal_summary=None,
        confidence_raw=0.85,
        metadata={
            "acled_event_id": 12345,
            "event_type": "Explosions/Remote violence",
            "sub_event_type": "Shelling/artillery/missile attack",
            "actor1": "Military Forces of Russia",
            "fatalities": 0,
            "source": "Ukrainian Ministry of Defence",
        },
        sweep_id="sweep-20240215T083000Z-a1b2c3d4",
    )


@pytest.fixture
def sample_candidate_event() -> CandidateEventCreate:
    """Plausible candidate event from the correlation engine."""
    return CandidateEventCreate(
        event_type_candidate="missile_launch",
        alert_tier=AlertTier.PRIORITY,
        time_window_start=datetime(2024, 2, 15, 8, 28, 0, tzinfo=timezone.utc),
        time_window_end=datetime(2024, 2, 15, 8, 35, 0, tzinfo=timezone.utc),
        lat=50.4501,
        lon=30.5234,
        location_radius_m=5000.0,
        source_count=3,
        domain_count=2,
        supporting_observations=[uuid4(), uuid4(), uuid4()],
        confidence_score=0.78,
        model_version="anomaly-v0.3.1",
        explanation_summary="Multi-source correlation: ACLED event + FIRMS thermal + ADS-B deviation",
        explanation_detail={
            "acled_match": True,
            "firms_hotspot_count": 2,
            "adsb_diversion_detected": True,
        },
    )


@pytest.fixture
def sample_historical_event() -> HistoricalReferenceEventCreate:
    """Plausible historical reference event with ISS geometry."""
    return HistoricalReferenceEventCreate(
        event_label="Missile strike on Kyiv energy infrastructure",
        datetime=datetime(2024, 1, 2, 5, 15, 0, tzinfo=timezone.utc),
        lat=50.4501,
        lon=30.5234,
        event_class="missile_impact",
        target_class="civilian_infra",
        weapon_class="cruise",
        source_provenance="acled_ukraine_2024",
        certainty_grade=CertaintyGrade.CONFIRMED,
        iss_geometry={
            "iss_lat": 48.12,
            "iss_lon": 32.45,
            "iss_alt_km": 420.5,
            "slant_range_km": 312.7,
            "elevation_angle_deg": 42.3,
            "ground_track_dist_km": 285.1,
            "time_in_view_s": 180.0,
            "solar_elevation_deg": -12.5,
            "solar_angle_iss_deg": 45.2,
            "observability_score": 0.72,
            "sensor_footprint_km2": 150000.0,
        },
        metadata={
            "acled_event_id": 9876,
            "fatalities": 0,
        },
    )


# ---------------------------------------------------------------------------
# FastAPI test client
# ---------------------------------------------------------------------------

@pytest_asyncio.fixture
async def api_client():
    """httpx.AsyncClient wired to the FastAPI test application.

    Uses ASGI transport so no real server is started.
    """
    from services.api.main import app

    async with httpx.AsyncClient(
        transport=httpx.ASGITransport(app=app),
        base_url="http://testserver",
    ) as client:
        yield client

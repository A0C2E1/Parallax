"""Tests for Pydantic v2 schemas — data contract validation."""

from __future__ import annotations

from datetime import datetime, timezone
from uuid import uuid4

import pytest
from pydantic import ValidationError

from services.shared.schemas import (
    AlertTier,
    CandidateEventCreate,
    CertaintyGrade,
    EventStatus,
    HealthStatus,
    ISSGeometry,
    ObservationCreate,
    SourceType,
    SweepResult,
)


class TestObservationCreate:
    def test_valid_full(self, sample_observation: ObservationCreate):
        """All fields populated — should serialize cleanly."""
        data = sample_observation.model_dump()
        assert data["source_type"] == "api_acled"
        assert data["source_name"] == "acled"
        assert data["lat"] == pytest.approx(50.4501)
        assert data["confidence_raw"] == pytest.approx(0.85)
        assert "acled_event_id" in data["metadata"]

    def test_minimal(self):
        """Only required fields — should succeed with defaults."""
        obs = ObservationCreate(
            source_type=SourceType.API_FIRMS,
            source_name="firms",
            timestamp_start=datetime(2024, 1, 1, tzinfo=timezone.utc),
        )
        assert obs.timestamp_end is None
        assert obs.lat is None
        assert obs.confidence_raw is None
        assert obs.sweep_id is None

    def test_confidence_too_high(self):
        """confidence_raw > 1.0 must be rejected."""
        with pytest.raises(ValidationError, match="confidence_raw"):
            ObservationCreate(
                source_type=SourceType.API_ACLED,
                source_name="acled",
                timestamp_start=datetime.now(timezone.utc),
                confidence_raw=1.5,
            )

    def test_confidence_too_low(self):
        """confidence_raw < 0.0 must be rejected."""
        with pytest.raises(ValidationError, match="confidence_raw"):
            ObservationCreate(
                source_type=SourceType.API_ACLED,
                source_name="acled",
                timestamp_start=datetime.now(timezone.utc),
                confidence_raw=-0.1,
            )

    def test_confidence_boundary_values(self):
        """0.0 and 1.0 are valid boundary values."""
        for val in [0.0, 1.0]:
            obs = ObservationCreate(
                source_type=SourceType.API_ACLED,
                source_name="acled",
                timestamp_start=datetime.now(timezone.utc),
                confidence_raw=val,
            )
            assert obs.confidence_raw == val


class TestSourceTypeEnum:
    ALL_SOURCE_TYPES = [
        "rf_flipper", "wifi_csi", "historical_conflict", "iss_ephemeris",
        "sdr_hackrf", "sdr_kraken", "api_acled", "api_gdelt", "api_firms",
        "api_adsb", "api_ais", "api_gps_jamming", "api_radiation", "api_noaa",
        "api_external",
    ]

    def test_all_15_source_types(self):
        """All 15 source types from the blueprint are present."""
        values = [st.value for st in SourceType]
        assert len(values) == 15
        for expected in self.ALL_SOURCE_TYPES:
            assert expected in values, f"Missing source type: {expected}"

    def test_invalid_source_type_rejected(self):
        """Unknown source type must be rejected."""
        with pytest.raises(ValidationError):
            ObservationCreate(
                source_type="api_unknown",
                source_name="test",
                timestamp_start=datetime.now(timezone.utc),
            )


class TestAlertTierEnum:
    def test_all_tiers(self):
        values = [t.value for t in AlertTier]
        assert set(values) == {"flash", "priority", "routine"}


class TestCandidateEventCreate:
    def test_confidence_bounds(self):
        """confidence_score outside 0-1 must be rejected."""
        with pytest.raises(ValidationError, match="confidence_score"):
            CandidateEventCreate(
                event_type_candidate="test",
                time_window_start=datetime.now(timezone.utc),
                time_window_end=datetime.now(timezone.utc),
                confidence_score=1.01,
                model_version="v0",
            )

    def test_valid_event(self, sample_candidate_event: CandidateEventCreate):
        data = sample_candidate_event.model_dump()
        assert data["alert_tier"] == "priority"
        assert data["source_count"] == 3
        assert len(data["supporting_observations"]) == 3


class TestISSGeometry:
    def test_valid_geometry(self):
        geom = ISSGeometry(
            iss_lat=48.12,
            iss_lon=32.45,
            iss_alt_km=420.5,
            slant_range_km=312.7,
            elevation_angle_deg=42.3,
            ground_track_dist_km=285.1,
            time_in_view_s=180.0,
            solar_elevation_deg=-12.5,
            solar_angle_iss_deg=45.2,
            observability_score=0.72,
            sensor_footprint_km2=150000.0,
        )
        assert geom.observability_score == pytest.approx(0.72)

    def test_observability_score_bounds(self):
        """observability_score outside 0-1 must be rejected."""
        with pytest.raises(ValidationError, match="observability_score"):
            ISSGeometry(
                iss_lat=0, iss_lon=0, iss_alt_km=400,
                slant_range_km=300, elevation_angle_deg=45,
                ground_track_dist_km=200, time_in_view_s=100,
                solar_elevation_deg=10, solar_angle_iss_deg=30,
                observability_score=1.5,
                sensor_footprint_km2=100000,
            )


class TestSweepResult:
    def test_mixed_results(self):
        result = SweepResult(
            sweep_id="sweep-20240215T083000Z-abcd1234",
            started_at=datetime(2024, 2, 15, 8, 30, 0, tzinfo=timezone.utc),
            completed_at=datetime(2024, 2, 15, 8, 31, 15, tzinfo=timezone.utc),
            sources_queried=["acled", "gdelt", "firms", "opensky"],
            sources_succeeded=["acled", "firms"],
            sources_failed=["gdelt", "opensky"],
            observation_count=42,
            observations=[],
        )
        assert len(result.sources_succeeded) == 2
        assert len(result.sources_failed) == 2
        assert result.observation_count == 42

"""Tests for the ISS orbital geometry computation engine.

The orbital geometry engine is numerically critical — these tests verify
that distance, angle, and score computations are correct within stated
tolerances.
"""

from __future__ import annotations

import math
from datetime import datetime, timezone

import pytest

from services.normalization.orbital_geometry import (
    OrbitalGeometryEngine,
    _elevation_angle,
    _nadir_footprint,
    _slant_range,
    _solar_elevation,
)
from services.shared.geo_utils import haversine

# Known ISS TLE for reproducible geometry tests
ISS_TLE_LINE1 = "1 25544U 98067A   24046.53779688  .00016717  00000-0  10270-3 0  9002"
ISS_TLE_LINE2 = "2 25544  51.6400 200.0000 0004000  90.0000 270.0000 15.50100000100001"


# ======================================================================
# Haversine
# ======================================================================


class TestHaversine:
    def test_new_york_to_london(self):
        """JFK (40.7128, -74.0060) → LHR (51.5074, -0.1278) ≈ 5 570 km."""
        dist = haversine(40.7128, -74.0060, 51.5074, -0.1278)
        assert dist == pytest.approx(5570, abs=15)

    def test_equator_one_degree(self):
        """One degree of longitude at the equator ≈ 111 km."""
        dist = haversine(0.0, 0.0, 0.0, 1.0)
        assert dist == pytest.approx(111.2, abs=1)

    def test_same_point(self):
        assert haversine(45.0, 90.0, 45.0, 90.0) == pytest.approx(0.0, abs=0.001)

    def test_antipodal(self):
        """Diametrically opposite points ≈ half circumference ≈ 20 015 km."""
        dist = haversine(0.0, 0.0, 0.0, 180.0)
        assert dist == pytest.approx(20015, abs=20)


# ======================================================================
# Elevation angle
# ======================================================================


class TestElevationAngle:
    def test_directly_overhead(self):
        """ISS directly above → elevation ≈ 90°."""
        elev = _elevation_angle(50.0, 30.0, 420.0, 50.0, 30.0)
        assert elev == pytest.approx(90.0, abs=1.0)

    def test_far_away(self):
        """ISS on the other side of the planet → low or negative elevation."""
        elev = _elevation_angle(50.0, 30.0, 420.0, -40.0, -150.0)
        assert elev < 0.0

    def test_moderate_distance(self):
        """ISS ~1000 km ground distance → positive elevation."""
        # ~9° ground distance at 420 km alt
        elev = _elevation_angle(50.0, 30.0, 420.0, 41.0, 30.0)
        assert elev > 0.0


# ======================================================================
# Slant range
# ======================================================================


class TestSlantRange:
    def test_directly_overhead(self):
        """Directly overhead: slant range ≈ satellite altitude."""
        sr = _slant_range(50.0, 30.0, 420.0, 50.0, 30.0, 0.0)
        assert sr == pytest.approx(420.0, abs=5.0)

    def test_far_away(self):
        """Far apart: slant range should be much larger than altitude."""
        sr = _slant_range(50.0, 30.0, 420.0, -40.0, -150.0)
        assert sr > 5000.0


# ======================================================================
# Solar elevation
# ======================================================================


class TestSolarElevation:
    def test_noon_equator(self):
        """Equator at ~solar noon (UTC 12:00, lon=0°) → high solar elevation."""
        # Near equinox (March 20)
        dt = datetime(2024, 3, 20, 12, 0, 0, tzinfo=timezone.utc)
        elev = _solar_elevation(0.0, 0.0, dt)
        assert elev > 60.0

    def test_midnight_equator(self):
        """Equator at midnight UTC (lon=0°) → negative solar elevation."""
        dt = datetime(2024, 3, 20, 0, 0, 0, tzinfo=timezone.utc)
        elev = _solar_elevation(0.0, 0.0, dt)
        assert elev < 0.0

    def test_polar_summer(self):
        """High arctic in June → sun should be above horizon even at midnight."""
        dt = datetime(2024, 6, 21, 0, 0, 0, tzinfo=timezone.utc)
        elev = _solar_elevation(70.0, 25.0, dt)
        # Midnight sun at 70°N in June — elevation positive or near zero
        assert elev > -5.0


# ======================================================================
# Nadir footprint
# ======================================================================


class TestNadirFootprint:
    def test_iss_altitude(self):
        """At 420 km: footprint should be large (order of 10⁵ km²)."""
        area = _nadir_footprint(420.0)
        assert area > 50_000.0
        assert area < 500_000.0

    def test_higher_altitude_larger_footprint(self):
        low = _nadir_footprint(300.0)
        high = _nadir_footprint(600.0)
        assert high > low


# ======================================================================
# Observability score
# ======================================================================


class TestObservabilityScore:
    @pytest.fixture
    def engine(self) -> OrbitalGeometryEngine:
        return OrbitalGeometryEngine(ISS_TLE_LINE1, ISS_TLE_LINE2)

    def test_overhead_high_score(self, engine: OrbitalGeometryEngine):
        score = engine._compute_observability_score(
            elevation_deg=80.0,
            slant_range_km=430.0,
            ground_track_dist_km=50.0,
            time_in_view_s=300.0,
            solar_elevation_deg=30.0,
        )
        assert score > 0.7

    def test_below_horizon_zero(self, engine: OrbitalGeometryEngine):
        score = engine._compute_observability_score(
            elevation_deg=5.0,  # below MIN_ELEVATION_DEG (10°)
            slant_range_km=2000.0,
            ground_track_dist_km=2000.0,
            time_in_view_s=0.0,
            solar_elevation_deg=30.0,
        )
        assert score == 0.0

    def test_nighttime_lower_than_daytime(self, engine: OrbitalGeometryEngine):
        day = engine._compute_observability_score(80.0, 430.0, 50.0, 300.0, 30.0)
        night = engine._compute_observability_score(80.0, 430.0, 50.0, 300.0, -20.0)
        assert day > night

    def test_score_bounded(self, engine: OrbitalGeometryEngine):
        score = engine._compute_observability_score(90.0, 420.0, 0.0, 600.0, 45.0)
        assert 0.0 <= score <= 1.0


# ======================================================================
# Full geometry computation
# ======================================================================


class TestComputeGeometry:
    @pytest.fixture
    def engine(self) -> OrbitalGeometryEngine:
        return OrbitalGeometryEngine(ISS_TLE_LINE1, ISS_TLE_LINE2)

    def test_full_output(self, engine: OrbitalGeometryEngine):
        """Compute geometry for Kyiv (50.45, 30.52) at a known time."""
        t = datetime(2024, 2, 15, 13, 0, 0, tzinfo=timezone.utc)
        result = engine.compute_geometry(50.45, 30.52, t)

        # All 11 fields present
        expected_keys = {
            "iss_lat", "iss_lon", "iss_alt_km",
            "slant_range_km", "elevation_angle_deg", "ground_track_dist_km",
            "time_in_view_s", "solar_elevation_deg", "solar_angle_iss_deg",
            "observability_score", "sensor_footprint_km2",
        }
        assert set(result.keys()) >= expected_keys

        # ISS altitude plausible
        assert 380.0 < result["iss_alt_km"] < 450.0

        # ISS latitude within inclination limits
        assert -52.0 <= result["iss_lat"] <= 52.0

        # Score is bounded
        assert 0.0 <= result["observability_score"] <= 1.0

        # Footprint is positive
        assert result["sensor_footprint_km2"] > 0.0

        # Slant range is positive
        assert result["slant_range_km"] > 0.0

    def test_batch(self, engine: OrbitalGeometryEngine):
        t = datetime(2024, 2, 15, 13, 0, 0, tzinfo=timezone.utc)
        events = [(50.45, 30.52, t), (48.86, 2.35, t)]
        results = engine.compute_geometry_batch(events)
        assert len(results) == 2
        for r in results:
            assert "iss_lat" in r

    def test_no_tle_raises(self):
        engine = OrbitalGeometryEngine()
        with pytest.raises(ValueError, match="No TLE"):
            engine.compute_geometry(50.0, 30.0, datetime.now(timezone.utc))


class TestEmptyGeometry:
    def test_all_zeros(self):
        result = OrbitalGeometryEngine._empty_geometry()
        assert all(v == 0.0 for v in result.values())
        assert "observability_score" in result

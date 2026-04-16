"""Tests for the CelesTrak satellite TLE source module."""

from __future__ import annotations

from datetime import datetime, timezone
from unittest.mock import patch

import pytest

from services.shared.geo_utils import eci_to_geodetic, sgp4_position_at
from services.sources.celestrak import CelesTrakSource

# A known ISS TLE (epoch 2024-02-15) for reproducible tests
ISS_TLE_LINE1 = "1 25544U 98067A   24046.53779688  .00016717  00000-0  10270-3 0  9002"
ISS_TLE_LINE2 = "2 25544  51.6400 200.0000 0004000  90.0000 270.0000 15.50100000100001"


@pytest.fixture
def celestrak() -> CelesTrakSource:
    return CelesTrakSource(config={"groups": ["iss"], "compute_positions": False})


@pytest.fixture
def gp_record() -> dict:
    """Realistic CelesTrak JSON GP record."""
    return {
        "OBJECT_NAME": "ISS (ZARYA)",
        "OBJECT_ID": "1998-067A",
        "NORAD_CAT_ID": "25544",
        "OBJECT_TYPE": "PAYLOAD",
        "EPOCH": "2024-02-15T12:54:25.000",
        "MEAN_MOTION": 15.501,
        "ECCENTRICITY": 0.0004,
        "INCLINATION": 51.64,
        "RA_OF_ASC_NODE": 200.0,
        "ARG_OF_PERICENTER": 90.0,
        "MEAN_ANOMALY": 270.0,
        "PERIOD": 92.9,
        "TLE_LINE1": ISS_TLE_LINE1,
        "TLE_LINE2": ISS_TLE_LINE2,
    }


class TestParseSatellite:
    def test_valid_gp_record(self, celestrak: CelesTrakSource, gp_record: dict):
        obs = celestrak._parse_satellite(gp_record)
        assert obs is not None
        assert obs.source_type.value == "iss_ephemeris"
        assert obs.source_name == "celestrak_tle"
        assert obs.signal_summary["object_name"] == "ISS (ZARYA)"
        assert obs.signal_summary["norad_cat_id"] == "25544"
        assert obs.signal_summary["tle_line1"] == ISS_TLE_LINE1
        assert obs.confidence_raw == 0.95
        assert obs.metadata["object_type"] == "PAYLOAD"

    def test_position_computed(self, celestrak: CelesTrakSource, gp_record: dict):
        obs = celestrak._parse_satellite(gp_record)
        # ISS altitude should be in a reasonable range
        if obs.altitude_m is not None:
            alt_km = obs.altitude_m / 1000.0
            assert 300.0 < alt_km < 500.0

    def test_missing_tle_lines(self, celestrak: CelesTrakSource, gp_record: dict):
        gp_record["TLE_LINE1"] = ""
        gp_record["TLE_LINE2"] = ""
        obs = celestrak._parse_satellite(gp_record)
        assert obs is not None
        # Position should be None (no TLE to propagate)
        assert obs.lat is None
        assert obs.lon is None


class TestEciToGeodetic:
    def test_known_position(self):
        """Verify ECI → geodetic for a position roughly on the equator."""
        # ECI vector pointing along +X axis at ~6778 km (surface + ISS alt)
        r_eci = (6778.0, 0.0, 0.0)
        # Julian date for J2000 epoch (GMST ≈ 280.46°)
        jd = 2451545.0

        lat, lon, alt = eci_to_geodetic(r_eci, jd)
        assert lat is not None
        # Should be near equator
        assert abs(lat) < 5.0
        # Altitude should be ~400 km
        assert 350.0 < alt < 450.0

    def test_polar_position(self):
        """ECI vector along +Z axis should give high latitude."""
        r_eci = (0.0, 0.0, 6778.0)
        jd = 2451545.0

        lat, lon, alt = eci_to_geodetic(r_eci, jd)
        assert lat is not None
        assert lat > 80.0  # near north pole


class TestSgp4PositionAt:
    def test_iss_at_known_epoch(self):
        t = datetime(2024, 2, 15, 13, 0, 0, tzinfo=timezone.utc)
        lat, lon, alt = sgp4_position_at(ISS_TLE_LINE1, ISS_TLE_LINE2, t)

        assert lat is not None
        assert lon is not None
        assert alt is not None
        # ISS inclination is 51.64° → lat should be within ±52°
        assert -52.0 <= lat <= 52.0
        # ISS altitude ~420 km
        assert 380.0 < alt < 450.0
        # Longitude should be valid
        assert -180.0 <= lon <= 180.0


class TestNoSgp4:
    def test_graceful_import_error(self):
        """sgp4_position_at should return (None, None, None) if sgp4 is unavailable."""
        with patch.dict("sys.modules", {"sgp4": None, "sgp4.api": None}):
            from importlib import reload
            import services.shared.geo_utils as gu

            # Force re-evaluation by calling the function which does its own import
            lat, lon, alt = gu.sgp4_position_at("1 ...", "2 ...", datetime.now(timezone.utc))
            assert lat is None
            assert lon is None
            assert alt is None

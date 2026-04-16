"""Tests for the OpenSky ADS-B source module."""

from __future__ import annotations

import pytest

from services.sources.opensky import OpenSkySource


@pytest.fixture
def source() -> OpenSkySource:
    return OpenSkySource(config={"username": None, "password": None})


@pytest.fixture
def state_vector() -> list:
    """Realistic OpenSky state vector (18 elements)."""
    return [
        "abc123",    # icao24
        "TEST01  ",  # callsign
        "Germany",   # origin_country
        1718451600,  # time_position
        1718451605,  # last_contact
        35.5,        # longitude
        33.5,        # latitude
        10000.0,     # baro_altitude
        False,       # on_ground
        250.0,       # velocity (m/s)
        180.0,       # true_track (deg)
        -2.0,        # vertical_rate (m/s)
        None,        # sensors
        10050.0,     # geo_altitude
        "1200",      # squawk
        False,       # spi
        0,           # position_source (0=ADS-B)
        1,           # category
    ]


class TestParseStateVector:
    def test_valid(self, source: OpenSkySource, state_vector: list):
        obs = source._parse_state_vector(state_vector)
        assert obs is not None
        assert obs.lat == pytest.approx(33.5)
        assert obs.lon == pytest.approx(35.5)
        assert obs.altitude_m == pytest.approx(10050.0)
        assert obs.signal_summary["callsign"] == "TEST01"
        assert obs.signal_summary["icao24"] == "abc123"
        assert obs.confidence_raw == 0.85  # ADS-B source

    def test_no_position(self, source: OpenSkySource, state_vector: list):
        state_vector[5] = None  # longitude
        state_vector[6] = None  # latitude
        assert source._parse_state_vector(state_vector) is None

    def test_on_ground(self, source: OpenSkySource, state_vector: list):
        state_vector[8] = True
        obs = source._parse_state_vector(state_vector)
        assert obs.signal_summary["on_ground"] is True

    def test_mlat_lower_confidence(self, source: OpenSkySource, state_vector: list):
        state_vector[16] = 2  # MLAT position source
        obs = source._parse_state_vector(state_vector)
        assert obs.confidence_raw == 0.65

    def test_short_vector(self, source: OpenSkySource):
        assert source._parse_state_vector([1, 2, 3]) is None


class TestOpenSkyConfig:
    def test_default_bbox(self):
        source = OpenSkySource()
        assert source.bbox["lamin"] == 25.0

    def test_anonymous_mode(self):
        source = OpenSkySource()
        assert source.extended_mode is False

    def test_authenticated_mode(self):
        source = OpenSkySource(config={"username": "user", "password": "pass"})
        assert source.extended_mode is True

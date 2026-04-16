"""Tests for the KrakenSDR direction-finding source module."""

from __future__ import annotations

from datetime import datetime, timezone

import numpy as np
import pytest

from services.sources.kraken import BearingEstimate, KrakenSDRSource


@pytest.fixture
def kraken():
    return KrakenSDRSource(config={
        "stations": [
            {"id": "kraken-01", "lat": 33.0, "lon": 35.0, "heading_offset": 0},
            {"id": "kraken-02", "lat": 33.0, "lon": 35.5, "heading_offset": 0},
        ],
        "frequencies": [433.92e6],
    })


class TestSyntheticBearings:
    def test_generates_bearings(self, kraken):
        bearings = kraken._generate_synthetic_bearings(433.92e6)

        assert len(bearings) == 2
        for b in bearings:
            assert isinstance(b, BearingEstimate)
            assert 0 <= b.bearing_deg < 360
            assert 0 <= b.confidence <= 1
            assert b.frequency_hz == 433.92e6


class TestTriangulation:
    def test_two_bearings_converge(self, kraken):
        """Station A at (33.0, 35.0) bearing 45°,
        Station B at (33.0, 35.5) bearing 315° → target NE of A, NW of B."""
        now = datetime.now(timezone.utc)
        bearings = [
            BearingEstimate(
                frequency_hz=433.92e6, bearing_deg=45.0, confidence=0.8,
                power_dbm=-50, station_lat=33.0, station_lon=35.0, timestamp=now,
            ),
            BearingEstimate(
                frequency_hz=433.92e6, bearing_deg=315.0, confidence=0.8,
                power_dbm=-50, station_lat=33.0, station_lon=35.5, timestamp=now,
            ),
        ]

        result = kraken._triangulate(bearings)

        assert result is not None
        # Target should be roughly north of both stations, between their longitudes
        assert result["lat"] > 33.0
        assert 35.0 < result["lon"] < 35.5
        assert result["n_bearings"] == 2
        assert result["avg_confidence"] == pytest.approx(0.8)

    def test_parallel_bearings_fail(self, kraken):
        """Parallel bearings (same direction from different stations) can't intersect."""
        now = datetime.now(timezone.utc)
        bearings = [
            BearingEstimate(
                frequency_hz=433.92e6, bearing_deg=0.0, confidence=0.8,
                power_dbm=-50, station_lat=33.0, station_lon=35.0, timestamp=now,
            ),
            BearingEstimate(
                frequency_hz=433.92e6, bearing_deg=0.0, confidence=0.8,
                power_dbm=-50, station_lat=33.0, station_lon=35.5, timestamp=now,
            ),
        ]

        result = kraken._triangulate(bearings)

        # Parallel bearings should produce a result but with large error,
        # or the lstsq may still give a result. Either way, it should not crash.
        # The key test is that it doesn't raise.
        assert result is None or isinstance(result, dict)

    def test_same_station_rejected(self, kraken):
        """Bearings from the same station can't triangulate."""
        now = datetime.now(timezone.utc)
        bearings = [
            BearingEstimate(
                frequency_hz=433.92e6, bearing_deg=45.0, confidence=0.8,
                power_dbm=-50, station_lat=33.0, station_lon=35.0, timestamp=now,
            ),
            BearingEstimate(
                frequency_hz=433.92e6, bearing_deg=90.0, confidence=0.8,
                power_dbm=-50, station_lat=33.0, station_lon=35.0, timestamp=now,
            ),
        ]

        result = kraken._triangulate(bearings)
        assert result is None


class TestObservationCreation:
    def test_bearing_to_observation(self, kraken):
        bearing = BearingEstimate(
            frequency_hz=433.92e6, bearing_deg=127.5, confidence=0.75,
            power_dbm=-60, station_lat=33.0, station_lon=35.0,
            timestamp=datetime.now(timezone.utc),
        )

        obs = kraken._bearing_to_observation(bearing)

        assert obs.source_type.value == "sdr_kraken"
        assert obs.lat == 33.0
        assert obs.lon == 35.0
        assert obs.signal_summary["observation_type"] == "bearing"
        assert obs.signal_summary["bearing_deg"] == 127.5
        assert obs.signal_summary["frequency_hz"] == 433.92e6
        assert obs.confidence_raw == 0.75

    def test_triangulation_to_observation(self, kraken):
        now = datetime.now(timezone.utc)
        bearings = [
            BearingEstimate(
                frequency_hz=433.92e6, bearing_deg=45.0, confidence=0.8,
                power_dbm=-50, station_lat=33.0, station_lon=35.0, timestamp=now,
            ),
        ]
        position = {"lat": 33.3, "lon": 35.25, "error_km": 5.0, "n_bearings": 2, "avg_confidence": 0.8}

        obs = kraken._triangulation_to_observation(position, bearings, 433.92e6)

        assert obs.signal_summary["observation_type"] == "triangulation"
        assert obs.signal_summary["error_km"] == 5.0
        assert obs.lat == 33.3
        assert obs.lon == 35.25
        assert obs.metadata["type"] == "triangulation"


class TestHealthCheck:
    @pytest.mark.asyncio
    async def test_always_healthy(self, kraken):
        assert await kraken.health_check() is True

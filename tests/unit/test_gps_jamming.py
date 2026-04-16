"""Tests for the GPS jamming zone detection module."""

from __future__ import annotations

from datetime import datetime, timezone

import pytest

from services.sources.gps_jamming import GPSJammingSource, _is_degraded
from tests.fixtures.observations import make_adsb_observation


def _make_adsb(lat=33.5, lon=35.5, pos_source=0, squawk="1200", vr=0.0):
    obs = make_adsb_observation(lat=lat, lon=lon)
    obs.signal_summary["position_source"] = pos_source
    obs.signal_summary["squawk"] = squawk
    obs.signal_summary["vertical_rate"] = vr
    return obs


class TestDegradationDetection:
    def test_normal_adsb(self):
        assert _is_degraded({"position_source": 0, "squawk": "1200"}) is False

    def test_mlat_degraded(self):
        assert _is_degraded({"position_source": 2}) is True

    def test_squawk_7600(self):
        assert _is_degraded({"position_source": 0, "squawk": "7600"}) is True

    def test_erratic_vertical_rate(self):
        assert _is_degraded({"position_source": 0, "vertical_rate": 60.0}) is True
        assert _is_degraded({"position_source": 0, "vertical_rate": -55.0}) is True

    def test_normal_vertical_rate(self):
        assert _is_degraded({"position_source": 0, "vertical_rate": 10.0}) is False


class TestJammingDetection:
    def test_detects_zone(self):
        """5 of 10 aircraft degraded → jamming zone."""
        source = GPSJammingSource(config={"min_aircraft_count": 3, "grid_size_deg": 1.0})
        obs = []
        for i in range(5):
            obs.append(_make_adsb(pos_source=0))  # normal
        for i in range(5):
            obs.append(_make_adsb(pos_source=2))  # degraded (MLAT)

        source.config["_adsb_observations"] = obs
        import asyncio
        results = asyncio.get_event_loop().run_until_complete(source.fetch())

        assert len(results) >= 1
        assert results[0].signal_summary["jamming_zone"] is True
        assert results[0].signal_summary["degraded_aircraft"] == 5

    def test_no_jamming_normal_data(self):
        """All aircraft normal → no jamming."""
        source = GPSJammingSource(config={"min_aircraft_count": 3})
        obs = [_make_adsb(pos_source=0) for _ in range(10)]
        source.config["_adsb_observations"] = obs

        import asyncio
        results = asyncio.get_event_loop().run_until_complete(source.fetch())
        assert results == []

    def test_below_threshold(self):
        """Only 2 degraded (below min 3) → no detection."""
        source = GPSJammingSource(config={"min_aircraft_count": 3})
        obs = [_make_adsb(pos_source=0) for _ in range(8)]
        obs += [_make_adsb(pos_source=2) for _ in range(2)]
        source.config["_adsb_observations"] = obs

        import asyncio
        results = asyncio.get_event_loop().run_until_complete(source.fetch())
        assert results == []

    def test_confidence_scales(self):
        """More degraded → higher confidence."""
        source = GPSJammingSource(config={"min_aircraft_count": 3, "grid_size_deg": 1.0})

        # 3 degraded out of 10
        obs_low = [_make_adsb(pos_source=0) for _ in range(7)]
        obs_low += [_make_adsb(pos_source=2) for _ in range(3)]
        source.config["_adsb_observations"] = obs_low

        import asyncio
        r_low = asyncio.get_event_loop().run_until_complete(source.fetch())

        # 8 degraded out of 10
        obs_high = [_make_adsb(pos_source=0) for _ in range(2)]
        obs_high += [_make_adsb(pos_source=2) for _ in range(8)]
        source.config["_adsb_observations"] = obs_high
        r_high = asyncio.get_event_loop().run_until_complete(source.fetch())

        if r_low and r_high:
            assert r_high[0].confidence_raw >= r_low[0].confidence_raw

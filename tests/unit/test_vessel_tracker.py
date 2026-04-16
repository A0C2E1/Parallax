"""Tests for the maritime AIS vessel tracker."""

from __future__ import annotations

from datetime import datetime, timezone, timedelta

import pytest

from services.sources.vessel_tracker import VesselState, VesselTracker, categorize_ship_type


@pytest.fixture
def tracker():
    return VesselTracker()


def _make_ais_obs(mmsi, ship_name, lat, lon, speed=12.0, course=180, heading=180,
                  ship_type="70", ts=None):
    class MockObs:
        def __init__(self):
            self.source_type = "api_ais"
            self.lat = lat
            self.lon = lon
            self.altitude_m = None
            self.timestamp_start = ts or datetime.now(timezone.utc)
            self.signal_summary = {
                "mmsi": mmsi,
                "ship_name": ship_name,
                "speed_knots": speed,
                "course_deg": course,
                "heading_deg": heading,
                "ship_type": ship_type,
                "nav_status": "0",
                "destination": "PIRAEUS",
            }
    return MockObs()


class TestVesselCreation:
    def test_new_vessel(self, tracker):
        obs = [_make_ais_obs("123456789", "EVER GIVEN", 30.0, 32.0)]
        result = tracker.update_from_observations(obs)
        assert result["active_vessels"] == 1
        assert result["new_vessels"] == 1
        assert "123456789" in tracker.vessels

    def test_vessel_name_updated(self, tracker):
        obs = [_make_ais_obs("123456789", "EVER GIVEN", 30.0, 32.0)]
        tracker.update_from_observations(obs)
        assert tracker.vessels["123456789"].ship_name == "EVER GIVEN"


class TestVesselTrail:
    def test_trail_builds(self, tracker):
        for i in range(3):
            obs = [_make_ais_obs("123456789", "TEST", 30.0 + i * 0.1, 32.0)]
            tracker.update_from_observations(obs)

        v = tracker.vessels["123456789"]
        assert len(v.positions) == 3
        assert len(v.trail_coords) == 3
        assert v.trail_coords[0] == [32.0, 30.0]  # [lon, lat]

    def test_distance_calculation(self, tracker):
        obs1 = [_make_ais_obs("123", "TEST", 30.0, 32.0)]
        obs2 = [_make_ais_obs("123", "TEST", 31.0, 32.0)]  # ~111km north
        tracker.update_from_observations(obs1)
        tracker.update_from_observations(obs2)

        v = tracker.vessels["123"]
        assert v.total_distance_nm > 50  # ~60 nautical miles


class TestVesselAnomalies:
    def test_sudden_stop(self, tracker):
        obs1 = [_make_ais_obs("123", "TEST", 30.0, 32.0, speed=15.0)]
        obs2 = [_make_ais_obs("123", "TEST", 30.1, 32.0, speed=0.2)]
        tracker.update_from_observations(obs1)
        result = tracker.update_from_observations(obs2)

        stops = [a for a in result["anomalies"] if a["type"] == "sudden_stop"]
        assert len(stops) == 1

    def test_normal_speed_no_anomaly(self, tracker):
        obs1 = [_make_ais_obs("123", "TEST", 30.0, 32.0, speed=12.0)]
        obs2 = [_make_ais_obs("123", "TEST", 30.1, 32.0, speed=11.5)]
        tracker.update_from_observations(obs1)
        result = tracker.update_from_observations(obs2)
        assert len(result["anomalies"]) == 0


class TestStaleVesselRemoval:
    def test_stale_removed(self, tracker):
        old_time = datetime.now(timezone.utc) - timedelta(hours=3)
        obs = [_make_ais_obs("123", "TEST", 30.0, 32.0, ts=old_time)]
        tracker.update_from_observations(obs)

        tracker.vessels["123"].last_seen = old_time
        result = tracker.update_from_observations([])

        assert "123" not in tracker.vessels
        assert len(result["lost_vessels"]) == 1


class TestShipTypeCategorization:
    @pytest.mark.parametrize("code,expected", [
        ("70", "cargo"), ("75", "cargo"),
        ("80", "tanker"), ("85", "tanker"),
        ("60", "passenger"),
        ("30", "fishing"),
        ("35", "military"),
        ("99", "other"),
    ])
    def test_categorize(self, code, expected):
        assert categorize_ship_type(code) == expected


class TestGeoJSON:
    def test_vessel_geojson(self, tracker):
        for i in range(3):
            obs = [_make_ais_obs("123", "CARGO SHIP", 30.0 + i * 0.1, 32.0, ship_type="70")]
            tracker.update_from_observations(obs)

        gj = tracker.get_all_tracks_geojson()
        assert gj["type"] == "FeatureCollection"

        routes = [f for f in gj["features"] if f["properties"]["feature_type"] == "route"]
        vessels = [f for f in gj["features"] if f["properties"]["feature_type"] == "vessel"]

        assert len(routes) == 1
        assert routes[0]["geometry"]["type"] == "LineString"
        assert len(vessels) == 1
        assert vessels[0]["properties"]["ship_category"] == "cargo"


class TestStats:
    def test_stats_breakdown(self, tracker):
        obs = [
            _make_ais_obs("1", "CARGO1", 30.0, 32.0, speed=12, ship_type="70"),
            _make_ais_obs("2", "TANKER1", 31.0, 33.0, speed=0.1, ship_type="80"),
        ]
        tracker.update_from_observations(obs)

        stats = tracker.get_stats()
        assert stats["active_vessels"] == 2
        assert stats["moving_count"] == 1
        assert stats["stationary_count"] == 1
        assert stats["type_breakdown"]["cargo"] == 1
        assert stats["type_breakdown"]["tanker"] == 1

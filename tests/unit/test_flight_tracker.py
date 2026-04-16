"""Tests for the ADS-B flight path tracker."""

from __future__ import annotations

from datetime import datetime, timezone, timedelta

import pytest

from services.sources.flight_tracker import AircraftState, FlightTracker


@pytest.fixture
def tracker():
    return FlightTracker()


def _make_adsb_obs(icao24, callsign, lat, lon, alt=10000, heading=90, speed=250,
                   squawk="", ts=None):
    """Create a mock ADS-B observation."""
    class MockObs:
        def __init__(self):
            self.source_type = "api_adsb"
            self.lat = lat
            self.lon = lon
            self.altitude_m = alt
            self.timestamp_start = ts or datetime.now(timezone.utc)
            self.signal_summary = {
                "icao24": icao24,
                "callsign": callsign,
                "heading_deg": heading,
                "velocity_m_s": speed,
                "squawk": squawk,
                "origin_country": "United States",
                "on_ground": False,
            }
    return MockObs()


class TestAircraftStateCreation:
    def test_update_new_aircraft(self, tracker):
        obs = [_make_adsb_obs("abc123", "UAL456", 33.5, 35.5)]
        result = tracker.update_from_observations(obs)

        assert result["active_aircraft"] == 1
        assert result["new_aircraft"] == 1
        assert "abc123" in tracker.aircraft

    def test_callsign_preserved(self, tracker):
        obs = [_make_adsb_obs("abc123", "DAL789", 33.5, 35.5)]
        tracker.update_from_observations(obs)
        assert tracker.aircraft["abc123"].callsign == "DAL789"


class TestFlightTrail:
    def test_trail_builds_over_updates(self, tracker):
        for i in range(5):
            obs = [_make_adsb_obs("abc123", "UAL1", 33.0 + i * 0.1, 35.0 + i * 0.1)]
            tracker.update_from_observations(obs)

        ac = tracker.aircraft["abc123"]
        assert len(ac.positions) == 5
        assert len(ac.trail_coords) == 5

    def test_trail_coords_format(self, tracker):
        obs = [_make_adsb_obs("abc123", "UAL1", 33.5, 35.5, alt=10000)]
        tracker.update_from_observations(obs)

        coords = tracker.aircraft["abc123"].trail_coords
        assert coords[0] == [35.5, 33.5, 10000]  # [lon, lat, alt]


class TestEmergencySquawk:
    @pytest.mark.parametrize("squawk,meaning", [
        ("7500", "hijack"),
        ("7600", "comm_failure"),
        ("7700", "emergency"),
    ])
    def test_emergency_squawk_detected(self, tracker, squawk, meaning):
        obs = [_make_adsb_obs("abc123", "UAL1", 33.5, 35.5, squawk=squawk)]
        result = tracker.update_from_observations(obs)

        assert len(result["emergency_squawks"]) == 1
        assert result["emergency_squawks"][0]["meaning"] == meaning

    def test_normal_squawk_no_emergency(self, tracker):
        obs = [_make_adsb_obs("abc123", "UAL1", 33.5, 35.5, squawk="1200")]
        result = tracker.update_from_observations(obs)
        assert len(result["emergency_squawks"]) == 0


class TestMilitaryDetection:
    @pytest.mark.parametrize("callsign", ["RCH123", "FORTE11", "DUKE01", "NATO99"])
    def test_military_callsign(self, tracker, callsign):
        obs = [_make_adsb_obs("abc123", callsign, 33.5, 35.5)]
        result = tracker.update_from_observations(obs)
        assert len(result["military_detected"]) == 1

    def test_civilian_not_military(self, tracker):
        obs = [_make_adsb_obs("abc123", "UAL456", 33.5, 35.5)]
        result = tracker.update_from_observations(obs)
        assert len(result["military_detected"]) == 0


class TestAnomalyDetection:
    def test_altitude_jump(self, tracker):
        obs1 = [_make_adsb_obs("abc123", "UAL1", 33.5, 35.5, alt=10000)]
        obs2 = [_make_adsb_obs("abc123", "UAL1", 33.6, 35.6, alt=15000)]
        obs3 = [_make_adsb_obs("abc123", "UAL1", 33.7, 35.7, alt=10000)]  # 5000m jump
        tracker.update_from_observations(obs1)
        tracker.update_from_observations(obs2)
        result = tracker.update_from_observations(obs3)

        anomalies = [a for a in result["anomalies"] if a["type"] == "altitude_jump"]
        assert len(anomalies) == 1

    def test_holding_pattern(self, tracker):
        # Generate oscillating headings: 0→90→0→90→... each step = 90° change
        # 10 steps × 90° = 900° cumulative > 720° threshold
        headings = [0, 90, 0, 90, 0, 90, 0, 90, 0, 90, 0, 90]
        for heading in headings:
            obs = [_make_adsb_obs("abc123", "UAL1", 33.5, 35.5, heading=heading)]
            result = tracker.update_from_observations(obs)

        anomalies = [a for a in result["anomalies"] if a["type"] == "holding_pattern"]
        assert len(anomalies) >= 1


class TestStaleAircraftRemoval:
    def test_stale_removed(self, tracker):
        old_time = datetime.now(timezone.utc) - timedelta(minutes=20)
        obs = [_make_adsb_obs("abc123", "UAL1", 33.5, 35.5, ts=old_time)]
        tracker.update_from_observations(obs)

        assert "abc123" in tracker.aircraft

        # Update with no obs for abc123 — should be removed if stale
        tracker.aircraft["abc123"].last_seen = old_time
        result = tracker.update_from_observations([])

        assert "abc123" not in tracker.aircraft
        assert len(result["lost_aircraft"]) == 1


class TestGeoJSON:
    def test_tracks_geojson_structure(self, tracker):
        for i in range(3):
            obs = [_make_adsb_obs("abc123", "UAL1", 33.0 + i * 0.1, 35.0)]
            tracker.update_from_observations(obs)

        gj = tracker.get_all_tracks_geojson()
        assert gj["type"] == "FeatureCollection"

        trails = [f for f in gj["features"] if f["properties"]["feature_type"] == "trail"]
        aircraft = [f for f in gj["features"] if f["properties"]["feature_type"] == "aircraft"]

        assert len(trails) == 1
        assert trails[0]["geometry"]["type"] == "LineString"
        assert len(aircraft) == 1
        assert aircraft[0]["geometry"]["type"] == "Point"
        assert aircraft[0]["properties"]["callsign"] == "UAL1"


class TestStats:
    def test_stats(self, tracker):
        obs = [
            _make_adsb_obs("abc123", "UAL1", 33.5, 35.5),
            _make_adsb_obs("def456", "FORTE11", 34.0, 36.0),
        ]
        tracker.update_from_observations(obs)

        stats = tracker.get_stats()
        assert stats["active_aircraft"] == 2
        assert stats["military_count"] == 1

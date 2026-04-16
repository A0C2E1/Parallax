"""ADS-B flight path tracker.

Maintains per-aircraft state across sweeps to build flight paths,
detect anomalous flight patterns, and correlate with conflict zones.

State tracking:
- Position history per ICAO24 (last N positions -> trail line)
- Speed/altitude anomalies (sudden changes)
- Squawk code monitoring (7500=hijack, 7600=comms, 7700=emergency)
- Military callsign detection
- Holding pattern detection (circular flight path)
- Stale aircraft cleanup (not seen for >15 minutes)
"""

from __future__ import annotations

import logging
import math
from dataclasses import dataclass, field
from datetime import datetime, timedelta, timezone

from services.shared.geo_utils import haversine


@dataclass
class AircraftState:
    """Per-aircraft state maintained across sweeps."""

    icao24: str
    callsign: str
    positions: list[dict] = field(default_factory=list)
    last_seen: datetime | None = None
    origin_country: str = ""
    squawk: str = ""
    on_ground: bool = False
    max_positions: int = 100

    def add_position(
        self,
        lat: float,
        lon: float,
        alt: float | None,
        heading: float | None,
        speed: float | None,
        timestamp: datetime,
    ):
        self.positions.append({
            "lat": lat,
            "lon": lon,
            "alt": alt or 0,
            "heading": heading or 0,
            "speed": speed or 0,
            "ts": timestamp.isoformat(),
        })
        if len(self.positions) > self.max_positions:
            self.positions = self.positions[-self.max_positions:]
        self.last_seen = timestamp

    @property
    def trail_coords(self) -> list[list[float]]:
        """GeoJSON-compatible coordinate array [lon, lat, alt]."""
        return [[p["lon"], p["lat"], p["alt"]] for p in self.positions]

    @property
    def total_distance_km(self) -> float:
        """Total distance flown across all tracked positions."""
        if len(self.positions) < 2:
            return 0.0
        total = 0.0
        for i in range(1, len(self.positions)):
            total += haversine(
                self.positions[i - 1]["lat"],
                self.positions[i - 1]["lon"],
                self.positions[i]["lat"],
                self.positions[i]["lon"],
            )
        return total


class FlightTracker:
    """Maintains flight state across sweep cycles and detects anomalies."""

    EMERGENCY_SQUAWKS = {
        "7500": "hijack",
        "7600": "comm_failure",
        "7700": "emergency",
    }

    MILITARY_PATTERNS = [
        "RCH", "DUKE", "EVAC", "NATO", "FORTE", "JAKE", "HOMER",
        "NCHO", "SPAR", "SAM", "EXEC", "VENUS", "MAZDA",
    ]

    STALE_THRESHOLD = timedelta(minutes=15)

    def __init__(self):
        self.aircraft: dict[str, AircraftState] = {}
        self.logger = logging.getLogger("flight_tracker")
        self._recent_anomalies: list[dict] = []
        self._max_anomalies = 200

    def update_from_observations(self, observations: list) -> dict:
        """Process ADS-B observations and update aircraft state.

        Returns summary of changes: new aircraft, lost aircraft, anomalies,
        emergency squawks, and military detections.
        """
        now = datetime.now(timezone.utc)
        result = {
            "active_aircraft": 0,
            "new_aircraft": 0,
            "lost_aircraft": [],
            "anomalies": [],
            "emergency_squawks": [],
            "military_detected": [],
        }

        seen_icao = set()

        for obs in observations:
            source = obs.source_type if isinstance(obs.source_type, str) else obs.source_type.value
            if source != "api_adsb":
                continue
            if obs.lat is None or obs.lon is None:
                continue

            ss = obs.signal_summary or {}
            icao24 = ss.get("icao24", "")
            if not icao24:
                continue

            callsign = (ss.get("callsign") or "").strip()
            seen_icao.add(icao24)

            # Create or update aircraft state
            if icao24 not in self.aircraft:
                self.aircraft[icao24] = AircraftState(
                    icao24=icao24,
                    callsign=callsign,
                    origin_country=ss.get("origin_country", ""),
                )
                result["new_aircraft"] += 1

            ac = self.aircraft[icao24]
            ac.callsign = callsign or ac.callsign
            ac.squawk = ss.get("squawk", "") or ac.squawk
            ac.on_ground = ss.get("on_ground", False)

            ac.add_position(
                lat=obs.lat,
                lon=obs.lon,
                alt=obs.altitude_m,
                heading=ss.get("heading_deg"),
                speed=ss.get("velocity_m_s"),
                timestamp=obs.timestamp_start,
            )

            # Emergency squawk detection
            if ac.squawk in self.EMERGENCY_SQUAWKS:
                result["emergency_squawks"].append({
                    "icao24": icao24,
                    "callsign": callsign,
                    "squawk": ac.squawk,
                    "meaning": self.EMERGENCY_SQUAWKS[ac.squawk],
                    "lat": obs.lat,
                    "lon": obs.lon,
                })

            # Military callsign detection
            if callsign and any(p in callsign.upper() for p in self.MILITARY_PATTERNS):
                result["military_detected"].append({
                    "icao24": icao24,
                    "callsign": callsign,
                    "lat": obs.lat,
                    "lon": obs.lon,
                    "origin_country": ac.origin_country,
                })

            # Flight anomaly detection
            anomalies = self._detect_anomalies(ac)
            result["anomalies"].extend(anomalies)

        # Detect lost aircraft (not seen in recent sweep)
        for icao24 in list(self.aircraft.keys()):
            ac = self.aircraft[icao24]
            if icao24 not in seen_icao and ac.last_seen:
                if (now - ac.last_seen) > self.STALE_THRESHOLD:
                    result["lost_aircraft"].append({
                        "icao24": icao24,
                        "callsign": ac.callsign,
                        "last_seen": ac.last_seen.isoformat(),
                        "last_lat": ac.positions[-1]["lat"] if ac.positions else None,
                        "last_lon": ac.positions[-1]["lon"] if ac.positions else None,
                    })
                    del self.aircraft[icao24]

        # Store recent anomalies
        self._recent_anomalies.extend(result["anomalies"])
        if len(self._recent_anomalies) > self._max_anomalies:
            self._recent_anomalies = self._recent_anomalies[-self._max_anomalies:]

        result["active_aircraft"] = len(self.aircraft)
        return result

    def _detect_anomalies(self, ac: AircraftState) -> list[dict]:
        """Detect anomalous flight patterns for a single aircraft."""
        anomalies = []
        if len(ac.positions) < 3:
            return anomalies

        latest = ac.positions[-1]
        prev = ac.positions[-2]

        # Sudden altitude change (>3000m between updates)
        alt_change = abs(latest["alt"] - prev["alt"])
        if alt_change > 3000 and latest["alt"] > 0 and prev["alt"] > 0:
            anomalies.append({
                "type": "altitude_jump",
                "icao24": ac.icao24,
                "callsign": ac.callsign,
                "detail": f"Altitude changed {alt_change:.0f}m",
                "lat": latest["lat"],
                "lon": latest["lon"],
                "timestamp": latest["ts"],
            })

        # Sudden speed change (>200 m/s)
        speed_change = abs(latest["speed"] - prev["speed"])
        if speed_change > 200 and prev["speed"] > 50:
            anomalies.append({
                "type": "speed_anomaly",
                "icao24": ac.icao24,
                "callsign": ac.callsign,
                "detail": f"Speed changed {speed_change:.0f} m/s",
                "lat": latest["lat"],
                "lon": latest["lon"],
                "timestamp": latest["ts"],
            })

        # Holding pattern detection (cumulative heading change > 720°)
        if len(ac.positions) >= 10:
            headings = [p["heading"] for p in ac.positions[-10:]]
            total_change = 0.0
            for i in range(1, len(headings)):
                delta = abs(headings[i] - headings[i - 1])
                if delta > 180:
                    delta = 360 - delta
                total_change += delta

            if total_change > 720:
                anomalies.append({
                    "type": "holding_pattern",
                    "icao24": ac.icao24,
                    "callsign": ac.callsign,
                    "detail": f"Possible holding pattern (heading delta={total_change:.0f} deg)",
                    "lat": latest["lat"],
                    "lon": latest["lon"],
                    "timestamp": latest["ts"],
                })

        return anomalies

    def get_all_tracks_geojson(self) -> dict:
        """Get all aircraft tracks as GeoJSON for map rendering.

        Returns a FeatureCollection with two feature types per aircraft:
        - LineString 'trail': the flight path
        - Point 'aircraft': current position with heading for icon rotation
        """
        features = []

        for icao24, ac in self.aircraft.items():
            is_military = any(p in ac.callsign.upper() for p in self.MILITARY_PATTERNS)
            is_emergency = ac.squawk in self.EMERGENCY_SQUAWKS

            # Trail line (need at least 2 positions)
            if len(ac.positions) >= 2:
                features.append({
                    "type": "Feature",
                    "geometry": {
                        "type": "LineString",
                        "coordinates": ac.trail_coords,
                    },
                    "properties": {
                        "icao24": icao24,
                        "callsign": ac.callsign,
                        "feature_type": "trail",
                        "origin_country": ac.origin_country,
                        "is_military": is_military,
                    },
                })

            # Current position marker
            if ac.positions:
                latest = ac.positions[-1]
                features.append({
                    "type": "Feature",
                    "geometry": {
                        "type": "Point",
                        "coordinates": [latest["lon"], latest["lat"]],
                    },
                    "properties": {
                        "icao24": icao24,
                        "callsign": ac.callsign,
                        "feature_type": "aircraft",
                        "altitude_m": latest["alt"],
                        "heading": latest["heading"],
                        "speed_ms": latest["speed"],
                        "squawk": ac.squawk,
                        "on_ground": ac.on_ground,
                        "origin_country": ac.origin_country,
                        "is_military": is_military,
                        "is_emergency": is_emergency,
                        "trail_length": len(ac.positions),
                        "distance_km": round(ac.total_distance_km, 1),
                    },
                })

        return {"type": "FeatureCollection", "features": features}

    def get_stats(self) -> dict:
        """Flight tracker summary statistics."""
        return {
            "active_aircraft": len(self.aircraft),
            "military_count": sum(
                1 for ac in self.aircraft.values()
                if any(p in ac.callsign.upper() for p in self.MILITARY_PATTERNS)
            ),
            "grounded_count": sum(1 for ac in self.aircraft.values() if ac.on_ground),
            "airborne_count": sum(1 for ac in self.aircraft.values() if not ac.on_ground),
            "emergency_count": sum(
                1 for ac in self.aircraft.values()
                if ac.squawk in self.EMERGENCY_SQUAWKS
            ),
            "total_tracked": len(self.aircraft),
        }

    def get_recent_anomalies(self, limit: int = 50) -> list[dict]:
        """Get recent flight anomalies."""
        return self._recent_anomalies[-limit:]


# ---------------------------------------------------------------------------
# Singleton for use across sweep cycles
# ---------------------------------------------------------------------------

_tracker: FlightTracker | None = None


def get_flight_tracker() -> FlightTracker:
    """Get or create the singleton FlightTracker."""
    global _tracker
    if _tracker is None:
        _tracker = FlightTracker()
    return _tracker

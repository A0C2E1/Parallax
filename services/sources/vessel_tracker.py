"""Maritime AIS vessel tracker.

Maintains per-vessel state across sweeps to build route histories,
detect anomalies, and visualize maritime traffic patterns.

Vessel anomalies:
- Sudden stop (speed drops from cruising to stationary)
- Speed spike (abnormal speed for vessel type)
- AIS gap (vessel disappears then reappears)
- Anchoring in unusual location (outside known anchorages)
"""

from __future__ import annotations

import logging
from dataclasses import dataclass, field
from datetime import datetime, timedelta, timezone

from services.shared.geo_utils import haversine


@dataclass
class VesselState:
    """Per-vessel state maintained across sweeps."""

    mmsi: str
    ship_name: str
    positions: list[dict] = field(default_factory=list)
    last_seen: datetime | None = None
    ship_type: str = ""
    nav_status: str = ""
    destination: str = ""
    flag: str = ""
    max_positions: int = 50

    def add_position(
        self,
        lat: float,
        lon: float,
        speed: float | None,
        course: float | None,
        heading: float | None,
        timestamp: datetime,
    ):
        self.positions.append({
            "lat": lat,
            "lon": lon,
            "speed_kts": speed or 0,
            "course_deg": course or 0,
            "heading_deg": heading or 0,
            "ts": timestamp.isoformat(),
        })
        if len(self.positions) > self.max_positions:
            self.positions = self.positions[-self.max_positions:]
        self.last_seen = timestamp

    @property
    def trail_coords(self) -> list[list[float]]:
        """GeoJSON coordinate array [lon, lat]."""
        return [[p["lon"], p["lat"]] for p in self.positions]

    @property
    def total_distance_nm(self) -> float:
        """Total distance in nautical miles."""
        if len(self.positions) < 2:
            return 0.0
        total_km = 0.0
        for i in range(1, len(self.positions)):
            total_km += haversine(
                self.positions[i - 1]["lat"], self.positions[i - 1]["lon"],
                self.positions[i]["lat"], self.positions[i]["lon"],
            )
        return total_km * 0.539957  # km to nautical miles


# Ship type categories for visualization
SHIP_TYPE_CATEGORIES = {
    "cargo": list(range(70, 80)),
    "tanker": list(range(80, 90)),
    "passenger": list(range(60, 70)),
    "fishing": [30],
    "tug": [31, 32, 52],
    "military": [35],
    "sailing": [36],
    "pleasure": [37],
}


def categorize_ship_type(ship_type_code: str) -> str:
    """Map AIS ship type code to a display category."""
    try:
        code = int(ship_type_code)
    except (ValueError, TypeError):
        return "other"
    for category, codes in SHIP_TYPE_CATEGORIES.items():
        if code in codes:
            return category
    return "other"


class VesselTracker:
    """Maintains vessel state across sweep cycles and detects anomalies."""

    STALE_THRESHOLD = timedelta(hours=2)

    def __init__(self):
        self.vessels: dict[str, VesselState] = {}
        self.logger = logging.getLogger("vessel_tracker")
        self._recent_anomalies: list[dict] = []
        self._max_anomalies = 200

    def update_from_observations(self, observations: list) -> dict:
        """Process AIS observations and update vessel state."""
        now = datetime.now(timezone.utc)
        result = {
            "active_vessels": 0,
            "new_vessels": 0,
            "lost_vessels": [],
            "anomalies": [],
        }

        seen_mmsi = set()

        for obs in observations:
            source = obs.source_type if isinstance(obs.source_type, str) else obs.source_type.value
            if source != "api_ais":
                continue
            if obs.lat is None or obs.lon is None:
                continue

            ss = obs.signal_summary or {}
            mmsi = str(ss.get("mmsi", ""))
            if not mmsi:
                continue

            seen_mmsi.add(mmsi)

            if mmsi not in self.vessels:
                self.vessels[mmsi] = VesselState(
                    mmsi=mmsi,
                    ship_name=ss.get("ship_name", ""),
                    ship_type=str(ss.get("ship_type", "")),
                )
                result["new_vessels"] += 1

            v = self.vessels[mmsi]
            v.ship_name = ss.get("ship_name", "") or v.ship_name
            v.nav_status = str(ss.get("nav_status", ""))
            v.destination = ss.get("destination", "") or v.destination
            v.flag = ss.get("flag", "") or v.flag

            v.add_position(
                lat=obs.lat,
                lon=obs.lon,
                speed=ss.get("speed_knots"),
                course=ss.get("course_deg"),
                heading=ss.get("heading_deg"),
                timestamp=obs.timestamp_start,
            )

            # Detect anomalies
            anomalies = self._detect_anomalies(v)
            result["anomalies"].extend(anomalies)

        # Prune stale vessels
        for mmsi in list(self.vessels.keys()):
            v = self.vessels[mmsi]
            if mmsi not in seen_mmsi and v.last_seen:
                if (now - v.last_seen) > self.STALE_THRESHOLD:
                    result["lost_vessels"].append({
                        "mmsi": mmsi,
                        "ship_name": v.ship_name,
                        "last_seen": v.last_seen.isoformat(),
                    })
                    del self.vessels[mmsi]

        self._recent_anomalies.extend(result["anomalies"])
        if len(self._recent_anomalies) > self._max_anomalies:
            self._recent_anomalies = self._recent_anomalies[-self._max_anomalies:]

        result["active_vessels"] = len(self.vessels)
        return result

    def _detect_anomalies(self, v: VesselState) -> list[dict]:
        """Detect anomalous vessel behavior."""
        anomalies = []
        if len(v.positions) < 2:
            return anomalies

        latest = v.positions[-1]
        prev = v.positions[-2]

        # Sudden stop (cruising → stationary)
        if prev["speed_kts"] > 5 and latest["speed_kts"] < 0.5:
            anomalies.append({
                "type": "sudden_stop",
                "mmsi": v.mmsi,
                "ship_name": v.ship_name,
                "detail": f"Speed dropped {prev['speed_kts']:.1f} → {latest['speed_kts']:.1f} kts",
                "lat": latest["lat"],
                "lon": latest["lon"],
            })

        # Speed spike (>30 knots for non-military)
        category = categorize_ship_type(v.ship_type)
        if latest["speed_kts"] > 30 and category not in ("military",):
            anomalies.append({
                "type": "speed_spike",
                "mmsi": v.mmsi,
                "ship_name": v.ship_name,
                "detail": f"Unusually high speed: {latest['speed_kts']:.1f} kts ({category})",
                "lat": latest["lat"],
                "lon": latest["lon"],
            })

        # Large position jump (possible AIS spoofing or gap)
        if len(v.positions) >= 2:
            dist = haversine(prev["lat"], prev["lon"], latest["lat"], latest["lon"])
            if dist > 200:  # >200km between updates
                anomalies.append({
                    "type": "position_jump",
                    "mmsi": v.mmsi,
                    "ship_name": v.ship_name,
                    "detail": f"Position jumped {dist:.0f} km",
                    "lat": latest["lat"],
                    "lon": latest["lon"],
                })

        return anomalies

    def get_all_tracks_geojson(self) -> dict:
        """Get all vessel tracks as GeoJSON for map rendering."""
        features = []

        for mmsi, v in self.vessels.items():
            category = categorize_ship_type(v.ship_type)

            # Route trail
            if len(v.positions) >= 2:
                features.append({
                    "type": "Feature",
                    "geometry": {
                        "type": "LineString",
                        "coordinates": v.trail_coords,
                    },
                    "properties": {
                        "mmsi": mmsi,
                        "ship_name": v.ship_name,
                        "feature_type": "route",
                        "ship_category": category,
                    },
                })

            # Current position
            if v.positions:
                latest = v.positions[-1]
                features.append({
                    "type": "Feature",
                    "geometry": {
                        "type": "Point",
                        "coordinates": [latest["lon"], latest["lat"]],
                    },
                    "properties": {
                        "mmsi": mmsi,
                        "ship_name": v.ship_name,
                        "feature_type": "vessel",
                        "speed_kts": latest["speed_kts"],
                        "course_deg": latest["course_deg"],
                        "heading_deg": latest["heading_deg"],
                        "nav_status": v.nav_status,
                        "ship_type": v.ship_type,
                        "ship_category": category,
                        "destination": v.destination,
                        "flag": v.flag,
                        "trail_length": len(v.positions),
                        "distance_nm": round(v.total_distance_nm, 1),
                    },
                })

        return {"type": "FeatureCollection", "features": features}

    def get_stats(self) -> dict:
        """Vessel tracker summary statistics."""
        type_counts: dict[str, int] = {}
        for v in self.vessels.values():
            cat = categorize_ship_type(v.ship_type)
            type_counts[cat] = type_counts.get(cat, 0) + 1

        return {
            "active_vessels": len(self.vessels),
            "type_breakdown": type_counts,
            "moving_count": sum(
                1 for v in self.vessels.values()
                if v.positions and v.positions[-1]["speed_kts"] > 0.5
            ),
            "stationary_count": sum(
                1 for v in self.vessels.values()
                if v.positions and v.positions[-1]["speed_kts"] <= 0.5
            ),
        }

    def get_recent_anomalies(self, limit: int = 50) -> list[dict]:
        return self._recent_anomalies[-limit:]


# Singleton
_tracker: VesselTracker | None = None


def get_vessel_tracker() -> VesselTracker:
    global _tracker
    if _tracker is None:
        _tracker = VesselTracker()
    return _tracker

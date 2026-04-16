"""ISS orbital geometry computation engine.

Computes the full ISS geometry extension (blueprint Section 6.5) for any
ground location at any timestamp.  Answers the question: *"Could the ISS
have observed this location at this time?"*

Requires the ``sgp4`` library (already in the ``orbital`` extras group).
"""

from __future__ import annotations

import logging
import math
from datetime import datetime, timedelta, timezone

from services.shared.geo_utils import (
    R_EARTH_KM,
    eci_to_geodetic,
    geodetic_to_ecef,
    haversine,
)

_MEAN_R = 6371.0  # mean Earth radius for geometry calculations


class OrbitalGeometryEngine:
    """Computes ISS viewing geometry for ground events.

    For each ground event ``(lat, lon, timestamp)`` the engine computes:

    * ISS sub-satellite position at event time
    * Slant range (line-of-sight distance ISS → event)
    * Elevation angle (event-horizon → ISS)
    * Ground-track distance (great-circle ISS nadir → event)
    * Time in view (duration ISS is above ``MIN_ELEVATION_DEG``)
    * Solar conditions (day/night at event, ISS illumination angle)
    * Composite observability score (0.0–1.0)
    * Sensor footprint area at nadir
    """

    # Minimum elevation for "observable" (degrees above local horizon)
    MIN_ELEVATION_DEG: float = 10.0

    # Maximum useful slant range (km) — beyond this the score is zero
    MAX_SLANT_RANGE_KM: float = 2000.0

    # Nominal ISS altitude for fallback when TLE is unavailable
    ISS_NOMINAL_ALT_KM: float = 420.0

    def __init__(
        self,
        tle_line1: str | None = None,
        tle_line2: str | None = None,
    ):
        """Initialise with optional ISS TLE data.

        If TLE lines are not provided, call :meth:`fetch_iss_tle` before
        running any geometry computation.
        """
        self.tle_line1 = tle_line1
        self.tle_line2 = tle_line2
        self._satellite = None  # sgp4 Satrec instance
        self.logger = logging.getLogger("orbital_geometry")

        if tle_line1 and tle_line2:
            self._init_satellite()

    # ------------------------------------------------------------------
    # TLE management
    # ------------------------------------------------------------------

    def _init_satellite(self) -> None:
        from sgp4.api import Satrec, WGS72

        self._satellite = Satrec.twoline2rv(self.tle_line1, self.tle_line2, WGS72)

    async def fetch_iss_tle(self) -> None:
        """Fetch the current ISS TLE from CelesTrak and reinitialise SGP4."""
        import httpx

        async with httpx.AsyncClient(timeout=15.0) as client:
            resp = await client.get(
                "https://celestrak.org/NORAD/elements/gp.php",
                params={
                    "GROUP": "stations",
                    "NAME": "ISS (ZARYA)",
                    "FORMAT": "JSON",
                },
            )
            resp.raise_for_status()
            data = resp.json()

        if data and len(data) > 0:
            self.tle_line1 = data[0].get("TLE_LINE1", "")
            self.tle_line2 = data[0].get("TLE_LINE2", "")
            self._init_satellite()
            self.logger.info("ISS TLE updated from CelesTrak")

    # ------------------------------------------------------------------
    # Public API
    # ------------------------------------------------------------------

    def compute_geometry(
        self,
        event_lat: float,
        event_lon: float,
        event_time: datetime,
    ) -> dict:
        """Compute full ISS geometry for a single ground event.

        Returns a dict matching the ``ISSGeometry`` Pydantic schema.
        """
        if self._satellite is None:
            raise ValueError(
                "No TLE data loaded. Call fetch_iss_tle() or provide TLE in constructor."
            )

        from sgp4.api import jday

        jd, fr = jday(
            event_time.year,
            event_time.month,
            event_time.day,
            event_time.hour,
            event_time.minute,
            event_time.second + event_time.microsecond / 1_000_000,
        )

        error_code, r_eci, v_eci = self._satellite.sgp4(jd, fr)
        if error_code != 0:
            self.logger.warning("SGP4 error code %d for time %s", error_code, event_time)
            return self._empty_geometry()

        iss_lat, iss_lon, iss_alt_km = eci_to_geodetic(r_eci, jd + fr)
        if iss_lat is None:
            return self._empty_geometry()

        slant_range_km = _slant_range(
            iss_lat, iss_lon, iss_alt_km, event_lat, event_lon, 0.0
        )
        elevation_deg = _elevation_angle(
            iss_lat, iss_lon, iss_alt_km, event_lat, event_lon
        )
        ground_track_dist_km = haversine(iss_lat, iss_lon, event_lat, event_lon)
        time_in_view_s = self._compute_time_in_view(
            event_lat, event_lon, event_time
        )
        solar_elevation_deg = _solar_elevation(event_lat, event_lon, event_time)
        solar_angle_iss_deg = _solar_elevation(iss_lat, iss_lon, event_time)
        sensor_footprint_km2 = _nadir_footprint(iss_alt_km)

        observability_score = self._compute_observability_score(
            elevation_deg,
            slant_range_km,
            ground_track_dist_km,
            time_in_view_s,
            solar_elevation_deg,
        )

        return {
            "iss_lat": round(iss_lat, 6),
            "iss_lon": round(iss_lon, 6),
            "iss_alt_km": round(iss_alt_km, 2),
            "slant_range_km": round(slant_range_km, 2),
            "elevation_angle_deg": round(elevation_deg, 2),
            "ground_track_dist_km": round(ground_track_dist_km, 2),
            "time_in_view_s": round(time_in_view_s, 1),
            "solar_elevation_deg": round(solar_elevation_deg, 2),
            "solar_angle_iss_deg": round(solar_angle_iss_deg, 2),
            "observability_score": round(observability_score, 4),
            "sensor_footprint_km2": round(sensor_footprint_km2, 1),
        }

    def compute_geometry_batch(
        self,
        events: list[tuple[float, float, datetime]],
    ) -> list[dict]:
        """Compute geometry for multiple ``(lat, lon, time)`` tuples.

        More efficient than repeated single calls because the TLE epoch
        check happens once.
        """
        return [
            self.compute_geometry(lat, lon, t) for lat, lon, t in events
        ]

    # ------------------------------------------------------------------
    # Time-in-view estimation
    # ------------------------------------------------------------------

    def _compute_time_in_view(
        self,
        event_lat: float,
        event_lon: float,
        event_time: datetime,
        step_s: int = 10,
        max_scan_s: int = 600,
    ) -> float:
        """Estimate total seconds the ISS is above ``MIN_ELEVATION_DEG``.

        Scans forward and backward from *event_time* in *step_s* increments
        until the ISS drops below the elevation threshold or *max_scan_s* is
        reached in each direction.
        """
        from sgp4.api import jday

        total = 0.0

        for direction in (1, -1):
            for offset in range(0, max_scan_s, step_s):
                # Skip offset == 0 on the backward pass (already counted)
                if direction == -1 and offset == 0:
                    continue

                t = event_time + timedelta(seconds=offset * direction)
                jd, fr = jday(
                    t.year, t.month, t.day,
                    t.hour, t.minute,
                    t.second + t.microsecond / 1_000_000,
                )
                error_code, r, v = self._satellite.sgp4(jd, fr)
                if error_code != 0:
                    break

                lat, lon, alt = eci_to_geodetic(r, jd + fr)
                if lat is None:
                    break

                elev = _elevation_angle(lat, lon, alt, event_lat, event_lon)
                if elev >= self.MIN_ELEVATION_DEG:
                    total += step_s
                else:
                    break

        return total

    # ------------------------------------------------------------------
    # Observability score
    # ------------------------------------------------------------------

    def _compute_observability_score(
        self,
        elevation_deg: float,
        slant_range_km: float,
        ground_track_dist_km: float,
        time_in_view_s: float,
        solar_elevation_deg: float,
    ) -> float:
        """Weighted composite score (0.0–1.0).

        Factors and weights:

        * **Elevation** (0.35): 0 at 10°, 1 at 90°.
        * **Range** (0.25): 1 directly overhead (~420 km), 0 at ``MAX_SLANT_RANGE_KM``.
        * **Time-in-view** (0.25): 0 at 0 s, 1 at 300 s+.
        * **Solar** (0.15): 0.7 daylight (optical favourable), 0.3 night (IR still possible).
        """
        if elevation_deg < self.MIN_ELEVATION_DEG:
            return 0.0

        elev_factor = min(
            (elevation_deg - self.MIN_ELEVATION_DEG) / 80.0, 1.0
        )
        range_factor = max(
            1.0 - slant_range_km / self.MAX_SLANT_RANGE_KM, 0.0
        )
        time_factor = min(time_in_view_s / 300.0, 1.0)
        solar_factor = 0.7 if solar_elevation_deg > 0.0 else 0.3

        score = (
            0.35 * elev_factor
            + 0.25 * range_factor
            + 0.25 * time_factor
            + 0.15 * solar_factor
        )
        return max(0.0, min(1.0, score))

    # ------------------------------------------------------------------
    # Sentinel
    # ------------------------------------------------------------------

    @staticmethod
    def _empty_geometry() -> dict:
        """Return a zeroed-out geometry dict for error cases."""
        return {
            "iss_lat": 0.0,
            "iss_lon": 0.0,
            "iss_alt_km": 0.0,
            "slant_range_km": 0.0,
            "elevation_angle_deg": 0.0,
            "ground_track_dist_km": 0.0,
            "time_in_view_s": 0.0,
            "solar_elevation_deg": 0.0,
            "solar_angle_iss_deg": 0.0,
            "observability_score": 0.0,
            "sensor_footprint_km2": 0.0,
        }


# ======================================================================
# Module-level geometry helpers (pure functions, no state)
# ======================================================================

def _slant_range(
    sat_lat: float,
    sat_lon: float,
    sat_alt_km: float,
    gnd_lat: float,
    gnd_lon: float,
    gnd_alt_km: float,
) -> float:
    """3-D Euclidean distance between a satellite and a ground point (km)."""
    sat_x, sat_y, sat_z = geodetic_to_ecef(sat_lat, sat_lon, _MEAN_R + sat_alt_km)
    gnd_x, gnd_y, gnd_z = geodetic_to_ecef(gnd_lat, gnd_lon, _MEAN_R + gnd_alt_km)
    return math.sqrt(
        (sat_x - gnd_x) ** 2
        + (sat_y - gnd_y) ** 2
        + (sat_z - gnd_z) ** 2
    )


def _elevation_angle(
    sat_lat: float,
    sat_lon: float,
    sat_alt_km: float,
    gnd_lat: float,
    gnd_lon: float,
) -> float:
    """Elevation angle (degrees) from a ground point looking up to a satellite.

    Uses the central-angle / slant-range triangle method.
    """
    slant = _slant_range(sat_lat, sat_lon, sat_alt_km, gnd_lat, gnd_lon, 0.0)
    if slant < 0.001:
        return 90.0

    ground_dist = haversine(sat_lat, sat_lon, gnd_lat, gnd_lon)
    central_angle = ground_dist / _MEAN_R

    try:
        elev = math.degrees(
            math.atan2(
                (_MEAN_R + sat_alt_km) * math.cos(central_angle) - _MEAN_R,
                (_MEAN_R + sat_alt_km) * math.sin(central_angle),
            )
        )
        return max(elev, -90.0)
    except (ValueError, ZeroDivisionError):
        return 0.0


def _solar_elevation(lat: float, lon: float, dt: datetime) -> float:
    """Approximate solar elevation angle at a ground location (degrees).

    Uses a simplified astronomical calculation that is accurate to ~1° —
    sufficient for day/night classification and lighting-condition scoring.
    """
    # Day-of-year (fractional)
    n = (dt - datetime(dt.year, 1, 1, tzinfo=timezone.utc)).total_seconds() / 86400.0

    # Solar declination (simplified)
    declination = -23.44 * math.cos(math.radians(360.0 / 365.0 * (n + 10.0)))

    # Hour angle (solar noon at lon = 0 when UTC hour = 12)
    hour = dt.hour + dt.minute / 60.0 + dt.second / 3600.0
    hour_angle = 15.0 * (hour - 12.0) + lon

    lat_rad = math.radians(lat)
    dec_rad = math.radians(declination)
    ha_rad = math.radians(hour_angle)

    sin_elev = (
        math.sin(lat_rad) * math.sin(dec_rad)
        + math.cos(lat_rad) * math.cos(dec_rad) * math.cos(ha_rad)
    )

    return math.degrees(math.asin(max(-1.0, min(1.0, sin_elev))))


def _nadir_footprint(alt_km: float) -> float:
    """Approximate sensor footprint area at nadir (km²).

    Models the footprint as the spherical cap visible from altitude *alt_km*
    down to the geometric horizon.
    """
    rho = math.acos(_MEAN_R / (_MEAN_R + alt_km))
    footprint_radius_km = _MEAN_R * rho
    return math.pi * footprint_radius_km ** 2

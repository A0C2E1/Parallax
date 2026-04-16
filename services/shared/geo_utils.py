"""Shared geodetic and orbital coordinate utilities.

Provides ECI↔geodetic conversions, great-circle distance, and ECEF transforms
used by both the CelesTrak source module and the orbital geometry engine.

All functions use WGS-84 ellipsoid parameters.
"""

from __future__ import annotations

import math

# ---------------------------------------------------------------------------
# WGS-84 ellipsoid constants
# ---------------------------------------------------------------------------
R_EARTH_KM: float = 6378.137
FLATTENING: float = 1.0 / 298.257223563
E2: float = FLATTENING * (2.0 - FLATTENING)  # first eccentricity squared


# ---------------------------------------------------------------------------
# ECI ↔ Geodetic
# ---------------------------------------------------------------------------

def eci_to_geodetic(
    r_eci: tuple[float, float, float],
    jd_total: float,
) -> tuple[float | None, float | None, float | None]:
    """Convert an ECI (Earth-Centered Inertial) position vector to geodetic
    latitude, longitude, and altitude.

    Uses GMST rotation for ECI→ECEF, then the iterative Bowring method for
    ECEF→geodetic with WGS-84 parameters (10 iterations for convergence).

    Args:
        r_eci: Position vector ``(x, y, z)`` in km, in the ECI (TEME) frame.
        jd_total: Julian Date (day + fraction) at the epoch of *r_eci*.

    Returns:
        ``(lat_deg, lon_deg, alt_km)`` rounded to 6 / 6 / 3 decimal places,
        or ``(None, None, None)`` on any error.
    """
    try:
        x_eci, y_eci, z_eci = r_eci

        # GMST (Greenwich Mean Sidereal Time) — IAU 1982 model
        T = (jd_total - 2_451_545.0) / 36_525.0
        gmst_deg = (
            280.46061837
            + 360.98564736629 * (jd_total - 2_451_545.0)
            + 0.000387933 * T * T
            - T * T * T / 38_710_000.0
        )
        gmst = math.radians(gmst_deg % 360.0)

        # ECI → ECEF rotation around Z-axis
        cos_g = math.cos(gmst)
        sin_g = math.sin(gmst)
        x = x_eci * cos_g + y_eci * sin_g
        y = -x_eci * sin_g + y_eci * cos_g
        z = z_eci

        # ECEF → geodetic (iterative Bowring)
        lon_rad = math.atan2(y, x)
        p = math.sqrt(x * x + y * y)

        # Initial latitude estimate
        lat_rad = math.atan2(z, p * (1.0 - E2))

        for _ in range(10):
            sin_lat = math.sin(lat_rad)
            N = R_EARTH_KM / math.sqrt(1.0 - E2 * sin_lat * sin_lat)
            lat_rad = math.atan2(z + E2 * N * sin_lat, p)

        sin_lat = math.sin(lat_rad)
        cos_lat = math.cos(lat_rad)
        N = R_EARTH_KM / math.sqrt(1.0 - E2 * sin_lat * sin_lat)

        if abs(cos_lat) > 1e-10:
            alt_km = p / cos_lat - N
        else:
            alt_km = abs(z) - N * (1.0 - E2)

        lat_deg = math.degrees(lat_rad)
        lon_deg = math.degrees(lon_rad)

        # Normalise longitude to [-180, +180]
        lon_deg = ((lon_deg + 180.0) % 360.0) - 180.0

        return round(lat_deg, 6), round(lon_deg, 6), round(alt_km, 3)
    except Exception:
        return None, None, None


# ---------------------------------------------------------------------------
# Geodetic ↔ ECEF (spherical approximation — sufficient for slant range)
# ---------------------------------------------------------------------------

def geodetic_to_ecef(
    lat_deg: float,
    lon_deg: float,
    radius_km: float,
) -> tuple[float, float, float]:
    """Convert geodetic (lat, lon, geocentric radius) to ECEF (x, y, z) in km.

    Uses a spherical approximation (no ellipsoid correction). Suitable for
    slant-range and elevation-angle computations where sub-km accuracy on
    the reference surface is acceptable.
    """
    lat_r = math.radians(lat_deg)
    lon_r = math.radians(lon_deg)
    x = radius_km * math.cos(lat_r) * math.cos(lon_r)
    y = radius_km * math.cos(lat_r) * math.sin(lon_r)
    z = radius_km * math.sin(lat_r)
    return x, y, z


# ---------------------------------------------------------------------------
# Great-circle distance
# ---------------------------------------------------------------------------

def haversine(lat1: float, lon1: float, lat2: float, lon2: float) -> float:
    """Great-circle distance between two points on a sphere, in km.

    Uses the Haversine formula with a mean Earth radius of 6 371 km.
    """
    R = 6371.0
    dlat = math.radians(lat2 - lat1)
    dlon = math.radians(lon2 - lon1)
    a = (
        math.sin(dlat / 2.0) ** 2
        + math.cos(math.radians(lat1))
        * math.cos(math.radians(lat2))
        * math.sin(dlon / 2.0) ** 2
    )
    return R * 2.0 * math.atan2(math.sqrt(a), math.sqrt(1.0 - a))


# ---------------------------------------------------------------------------
# SGP4 convenience wrapper
# ---------------------------------------------------------------------------

def sgp4_position_at(
    tle_line1: str,
    tle_line2: str,
    t: "datetime.datetime",
) -> tuple[float | None, float | None, float | None]:
    """Return ``(lat, lon, alt_km)`` at time *t* using SGP4 propagation.

    Gracefully returns ``(None, None, None)`` on any error, including a
    missing ``sgp4`` library.
    """
    try:
        from sgp4.api import Satrec, WGS72, jday
    except ImportError:
        return None, None, None

    try:
        sat = Satrec.twoline2rv(tle_line1, tle_line2, WGS72)
        jd, fr = jday(
            t.year, t.month, t.day,
            t.hour, t.minute,
            t.second + t.microsecond / 1_000_000,
        )
        error_code, r_eci, _ = sat.sgp4(jd, fr)
        if error_code != 0:
            return None, None, None
        return eci_to_geodetic(r_eci, jd + fr)
    except Exception:
        return None, None, None

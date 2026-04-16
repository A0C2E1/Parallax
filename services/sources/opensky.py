"""OpenSky Network ADS-B flight tracking source module.

Fetches real-time aircraft state vectors from the OpenSky REST API.
Free tier: anonymous access with rate limits (10 s between requests,
400 daily). Authenticated: 5 s between requests.

Provides aircraft position, altitude, velocity, heading, callsign,
and transponder data.

API docs: https://openskynetwork.github.io/opensky-api/
"""

from __future__ import annotations

import os
from datetime import datetime, timezone

import httpx

from services.shared.schemas import ObservationCreate, SourceType
from services.sources.base import BaseSource

# State vector field indices (OpenSky /states/all response)
_ICAO24 = 0
_CALLSIGN = 1
_ORIGIN_COUNTRY = 2
_TIME_POSITION = 3
_LAST_CONTACT = 4
_LONGITUDE = 5
_LATITUDE = 6
_BARO_ALTITUDE = 7
_ON_GROUND = 8
_VELOCITY = 9
_TRUE_TRACK = 10
_VERTICAL_RATE = 11
_SENSORS = 12
_GEO_ALTITUDE = 13
_SQUAWK = 14
_SPI = 15
_POSITION_SOURCE = 16
_CATEGORY = 17


class OpenSkySource(BaseSource):
    source_type = SourceType.API_ADSB
    source_name = "opensky_adsb"

    API_BASE = "https://opensky-network.org/api"

    def __init__(self, config: dict | None = None):
        super().__init__(config)
        self.username = self.config.get("username") or os.environ.get(
            "OPENSKY_USERNAME"
        )
        self.password = self.config.get("password") or os.environ.get(
            "OPENSKY_PASSWORD"
        )

        # Default bounding box: Middle East / conflict zone
        self.bbox: dict[str, float] = self.config.get(
            "bbox",
            {"lamin": 25.0, "lamax": 42.0, "lomin": 30.0, "lomax": 55.0},
        )

        self.extended_mode = bool(self.username)

    # ------------------------------------------------------------------
    # Fetch
    # ------------------------------------------------------------------

    async def fetch(self) -> list[ObservationCreate]:
        """Fetch aircraft state vectors from OpenSky.

        The ``/states/all`` endpoint returns a JSON object with:

        * ``time`` — UNIX timestamp of the state vector snapshot
        * ``states`` — array of state vectors, each an 18-element list:
          ``[icao24, callsign, origin_country, time_position, last_contact,
          longitude, latitude, baro_altitude, on_ground, velocity,
          true_track, vertical_rate, sensors, geo_altitude, squawk,
          spi, position_source, category]``
        """
        try:
            client = await self.get_client()

            params = {
                "lamin": self.bbox["lamin"],
                "lamax": self.bbox["lamax"],
                "lomin": self.bbox["lomin"],
                "lomax": self.bbox["lomax"],
            }

            auth = (
                (self.username, self.password)
                if self.username and self.password
                else None
            )

            response = await client.get(
                f"{self.API_BASE}/states/all",
                params=params,
                auth=auth,
                timeout=30.0,
            )
            response.raise_for_status()
            data = response.json()

            states = data.get("states") or []
            if not states:
                self.logger.info("OpenSky: no aircraft in bounding box")
                return []

            observations: list[ObservationCreate] = []
            for sv in states:
                obs = self._parse_state_vector(sv)
                if obs is not None:
                    observations.append(obs)

            self.logger.info(
                "OpenSky: %d observations from %d state vectors",
                len(observations),
                len(states),
            )
            return observations

        except httpx.HTTPStatusError as exc:
            if exc.response.status_code == 429:
                self.logger.warning("OpenSky: rate limited — backing off")
            else:
                self.logger.error("OpenSky HTTP %d: %s", exc.response.status_code, exc)
            return []
        except Exception as exc:
            self.logger.error("OpenSky error: %s", exc, exc_info=True)
            return []

    # ------------------------------------------------------------------
    # State vector parsing
    # ------------------------------------------------------------------

    def _parse_state_vector(self, sv: list) -> ObservationCreate | None:
        """Parse a single OpenSky state vector array."""
        try:
            if len(sv) < 17:
                return None

            lat = sv[_LATITUDE]
            lon = sv[_LONGITUDE]
            if lat is None or lon is None:
                return None

            icao24 = sv[_ICAO24] or ""
            callsign = (sv[_CALLSIGN] or "").strip()
            origin = sv[_ORIGIN_COUNTRY] or ""
            baro_alt = sv[_BARO_ALTITUDE]
            on_ground = sv[_ON_GROUND]
            velocity = sv[_VELOCITY]  # m/s
            heading = sv[_TRUE_TRACK]  # degrees clockwise from north
            vert_rate = sv[_VERTICAL_RATE]  # m/s
            geo_alt = sv[_GEO_ALTITUDE]
            squawk = sv[_SQUAWK]
            pos_source = sv[_POSITION_SOURCE] if len(sv) > _POSITION_SOURCE else 0
            category = sv[_CATEGORY] if len(sv) > _CATEGORY else 0

            altitude_m = geo_alt or baro_alt

            signal_summary = {
                "icao24": icao24,
                "callsign": callsign,
                "origin_country": origin,
                "on_ground": on_ground,
                "velocity": _safe_float(velocity),
                "heading": _safe_float(heading),
                "vertical_rate": _safe_float(vert_rate),
                "squawk": squawk,
                "position_source": pos_source,
                "category": category,
                "baro_altitude_m": _safe_float(baro_alt),
                "geo_altitude_m": _safe_float(geo_alt),
            }

            # ADS-B (source 0) is the most reliable position source
            confidence = 0.85 if pos_source == 0 else 0.65

            return self._make_observation(
                timestamp_start=datetime.now(timezone.utc),
                lat=float(lat),
                lon=float(lon),
                altitude_m=float(altitude_m) if altitude_m is not None else None,
                signal_summary=signal_summary,
                confidence_raw=confidence,
                metadata={
                    "icao24": icao24,
                    "callsign": callsign,
                    "origin_country": origin,
                },
            )
        except Exception as exc:
            self.logger.debug("State vector parse error: %s", exc)
            return None

    # ------------------------------------------------------------------
    # Health check
    # ------------------------------------------------------------------

    async def health_check(self) -> bool:
        """Quick API probe using a small bounding box (NYC area)."""
        try:
            client = await self.get_client()
            resp = await client.get(
                f"{self.API_BASE}/states/all",
                params={"lamin": 40, "lamax": 41, "lomin": -74, "lomax": -73},
                timeout=10.0,
            )
            return resp.status_code == 200
        except Exception:
            return False


# ======================================================================
# Helpers
# ======================================================================


def _safe_float(val) -> float | None:
    """Convert to float, returning None for missing/invalid values."""
    if val is None:
        return None
    try:
        return float(val)
    except (TypeError, ValueError):
        return None

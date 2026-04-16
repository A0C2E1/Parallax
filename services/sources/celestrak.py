"""CelesTrak satellite TLE source module with SGP4 orbital propagation.

Fetches Two-Line Element sets for ISS and other satellites from CelesTrak
(free, no API key). Computes satellite positions using SGP4 propagation.
Foundation for orbital observability scoring.

API docs: https://celestrak.org/NORAD/documentation/
"""

from __future__ import annotations

import math
from datetime import datetime, timedelta, timezone

import httpx

from services.shared.geo_utils import eci_to_geodetic, sgp4_position_at
from services.shared.schemas import ObservationCreate, SourceType
from services.sources.base import BaseSource


class CelesTrakSource(BaseSource):
    source_type = SourceType.ISS_EPHEMERIS
    source_name = "celestrak_tle"

    # CelesTrak General Perturbations API
    GP_API = "https://celestrak.org/NORAD/elements/gp.php"

    # Pre-defined satellite groups
    SATELLITE_GROUPS: dict[str, dict[str, str]] = {
        "iss": {"GROUP": "stations", "NAME": "ISS (ZARYA)"},
        "active": {"GROUP": "active"},
        "starlink": {"GROUP": "starlink"},
    }

    def __init__(self, config: dict | None = None):
        super().__init__(config)
        self.groups: list[str] = self.config.get("groups", ["iss"])
        self.compute_positions: bool = self.config.get("compute_positions", True)
        self.position_interval_s: int = self.config.get("position_interval_s", 60)
        self.lookahead_minutes: int = self.config.get("lookahead_minutes", 90)

    # ------------------------------------------------------------------
    # Public interface
    # ------------------------------------------------------------------

    async def fetch(self) -> list[ObservationCreate]:
        """Fetch TLE data from CelesTrak and optionally propagate positions."""
        try:
            client = await self.get_client()
            observations: list[ObservationCreate] = []

            for group_key in self.groups:
                group_params = self.SATELLITE_GROUPS.get(group_key)
                if group_params is None:
                    self.logger.warning("Unknown satellite group: %s", group_key)
                    continue

                params: dict[str, str] = {"FORMAT": "JSON"}
                params.update(group_params)

                response = await client.get(self.GP_API, params=params)
                response.raise_for_status()

                satellites = response.json()
                if not isinstance(satellites, list):
                    self.logger.warning(
                        "CelesTrak: unexpected response for group '%s'", group_key
                    )
                    continue

                for sat_data in satellites:
                    tle_obs = self._parse_satellite(sat_data)
                    if tle_obs is not None:
                        observations.append(tle_obs)

                    if self.compute_positions:
                        observations.extend(self._propagate_ground_track(sat_data))

                self.logger.info(
                    "CelesTrak: processed %d satellites in group '%s'",
                    len(satellites),
                    group_key,
                )

            self.logger.info("CelesTrak: total %d observations", len(observations))
            return observations

        except httpx.HTTPError as e:
            self.logger.error("CelesTrak HTTP error: %s", e)
            return []
        except Exception as e:
            self.logger.error("CelesTrak unexpected error: %s", e, exc_info=True)
            return []

    async def health_check(self) -> bool:
        """Verify CelesTrak API is reachable by fetching the ISS TLE."""
        try:
            client = await self.get_client()
            resp = await client.get(
                self.GP_API,
                params={"GROUP": "stations", "NAME": "ISS (ZARYA)", "FORMAT": "JSON"},
            )
            return resp.status_code == 200
        except Exception:
            return False

    # ------------------------------------------------------------------
    # TLE parsing
    # ------------------------------------------------------------------

    def _parse_satellite(self, sat_data: dict) -> ObservationCreate | None:
        """Parse CelesTrak JSON GP record into an Observation."""
        try:
            object_name = sat_data.get("OBJECT_NAME", "UNKNOWN")
            norad_id = sat_data.get("NORAD_CAT_ID", "")
            tle_line1 = sat_data.get("TLE_LINE1", "")
            tle_line2 = sat_data.get("TLE_LINE2", "")
            epoch_str = sat_data.get("EPOCH", "")

            now = datetime.now(timezone.utc)
            lat, lon, alt_km = None, None, None

            if tle_line1 and tle_line2:
                lat, lon, alt_km = sgp4_position_at(tle_line1, tle_line2, now)

            signal_summary = {
                "object_name": object_name,
                "norad_cat_id": norad_id,
                "epoch": epoch_str,
                "mean_motion": sat_data.get("MEAN_MOTION"),
                "eccentricity": sat_data.get("ECCENTRICITY"),
                "inclination": sat_data.get("INCLINATION"),
                "ra_of_asc_node": sat_data.get("RA_OF_ASC_NODE"),
                "arg_of_pericenter": sat_data.get("ARG_OF_PERICENTER"),
                "mean_anomaly": sat_data.get("MEAN_ANOMALY"),
                "period_minutes": sat_data.get("PERIOD"),
                "tle_line1": tle_line1,
                "tle_line2": tle_line2,
            }

            return self._make_observation(
                timestamp_start=now,
                lat=lat,
                lon=lon,
                altitude_m=alt_km * 1000.0 if alt_km is not None else None,
                signal_summary=signal_summary,
                confidence_raw=0.95,
                metadata={
                    "norad_cat_id": norad_id,
                    "object_name": object_name,
                    "object_type": sat_data.get("OBJECT_TYPE", ""),
                },
            )
        except ImportError:
            self.logger.error("sgp4 library not installed. Run: pip install sgp4")
            return None
        except Exception as e:
            self.logger.warning("CelesTrak: failed to parse satellite: %s", e)
            return None

    # ------------------------------------------------------------------
    # SGP4 propagation
    # ------------------------------------------------------------------

    def _propagate_ground_track(
        self, sat_data: dict
    ) -> list[ObservationCreate]:
        """Compute propagated positions at ``position_interval_s`` intervals."""
        tle_line1 = sat_data.get("TLE_LINE1", "")
        tle_line2 = sat_data.get("TLE_LINE2", "")
        object_name = sat_data.get("OBJECT_NAME", "UNKNOWN")

        if not tle_line1 or not tle_line2:
            return []

        try:
            from sgp4.api import Satrec, WGS72, jday
        except ImportError:
            return []

        observations: list[ObservationCreate] = []

        try:
            satellite = Satrec.twoline2rv(tle_line1, tle_line2, WGS72)
            now = datetime.now(timezone.utc)
            total_seconds = self.lookahead_minutes * 60

            for offset_s in range(0, total_seconds, self.position_interval_s):
                t = now + timedelta(seconds=offset_s)
                jd, fr = jday(
                    t.year, t.month, t.day,
                    t.hour, t.minute,
                    t.second + t.microsecond / 1_000_000,
                )

                error_code, r_eci, v_eci = satellite.sgp4(jd, fr)
                if error_code != 0:
                    continue

                lat, lon, alt_km = eci_to_geodetic(r_eci, jd + fr)
                if lat is None:
                    continue

                speed_km_s = math.sqrt(
                    v_eci[0] ** 2 + v_eci[1] ** 2 + v_eci[2] ** 2
                )

                observations.append(
                    self._make_observation(
                        timestamp_start=t,
                        lat=lat,
                        lon=lon,
                        altitude_m=alt_km * 1000.0,
                        signal_summary={
                            "object_name": object_name,
                            "position_type": "propagated",
                            "velocity_km_s": round(speed_km_s, 4),
                        },
                        confidence_raw=0.90,
                        metadata={"propagation_offset_s": offset_s},
                    )
                )
        except Exception as e:
            self.logger.debug("Position computation error: %s", e)

        return observations

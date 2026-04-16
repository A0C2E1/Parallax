"""NASA FIRMS satellite thermal anomaly source module.

Fetches active fire/thermal detections from MODIS and VIIRS instruments.
Requires a free MAP_KEY from firms.modaps.eosdis.nasa.gov (60-second signup).
Thermal anomalies can indicate fires, explosions, industrial activity, and
military events.

API docs: https://firms.modaps.eosdis.nasa.gov/api/
"""

from __future__ import annotations

import csv
import os
from datetime import datetime, timezone
from io import StringIO

import httpx

from services.shared.schemas import ObservationCreate, SourceType
from services.sources.base import BaseSource


class FIRMSSource(BaseSource):
    source_type = SourceType.API_FIRMS
    source_name = "nasa_firms_thermal"

    # FIRMS Area CSV endpoint for near-real-time data
    API_BASE = "https://firms.modaps.eosdis.nasa.gov/api/area/csv"

    # Available satellite/instrument sources
    SOURCES = {
        "VIIRS_SNPP": "VIIRS_SNPP_NRT",
        "VIIRS_NOAA20": "VIIRS_NOAA20_NRT",
        "VIIRS_NOAA21": "VIIRS_NOAA21_NRT",
        "MODIS": "MODIS_NRT",
    }

    def __init__(self, config: dict | None = None):
        super().__init__(config)
        self.map_key = self.config.get("map_key") or os.environ.get("FIRMS_MAP_KEY")
        if not self.map_key:
            self.logger.warning("FIRMS MAP_KEY not configured. Source unavailable.")

        # VIIRS SNPP has the best spatial resolution (375 m)
        self.satellite_source: str = self.config.get(
            "satellite_source", "VIIRS_SNPP_NRT"
        )

        # Geographic filter — "world" or "west_lon,south_lat,east_lon,north_lat"
        self.area: str = self.config.get("area", "world")

        # Day range: 1 = last 24 h, 2 = last 48 h, … up to 10
        self.day_range: int = self.config.get("day_range", 1)

        # Minimum confidence tier to keep: "low", "nominal", or "high"
        self.min_confidence: str = self.config.get("min_confidence", "nominal")

    async def fetch(self) -> list[ObservationCreate]:
        """Fetch thermal anomalies from the FIRMS Area CSV endpoint.

        FIRMS CSV columns (VIIRS)::

            latitude, longitude, bright_ti4, scan, track, acq_date, acq_time,
            satellite, instrument, confidence, version, bright_ti5, frp,
            daynight, type

        Key fields:

        * ``bright_ti4`` / ``bright_ti5`` — brightness temperature (Kelvin)
        * ``frp`` — Fire Radiative Power (MW); higher = more intense
        * ``confidence`` — low, nominal, high
        * ``daynight`` — D or N
        * ``type`` — 0 vegetation, 1 active volcano, 2 other static, 3 offshore
        """
        if not self.map_key:
            self.logger.error("FIRMS MAP_KEY missing. Skipping fetch.")
            return []

        try:
            client = await self.get_client()

            # URL pattern: /api/area/csv/{KEY}/{SOURCE}/{AREA}/{DAYS}
            url = (
                f"{self.API_BASE}/{self.map_key}/"
                f"{self.satellite_source}/{self.area}/{self.day_range}"
            )

            response = await client.get(url, timeout=60.0)
            response.raise_for_status()

            reader = csv.DictReader(StringIO(response.text))
            observations: list[ObservationCreate] = []

            for row in reader:
                obs = self._parse_row(row)
                if obs is not None:
                    observations.append(obs)

            self.logger.info(
                "FIRMS: fetched %d thermal observations", len(observations)
            )
            return observations

        except httpx.HTTPError as e:
            self.logger.error("FIRMS HTTP error: %s", e)
            return []
        except Exception as e:
            self.logger.error("FIRMS unexpected error: %s", e, exc_info=True)
            return []

    # ------------------------------------------------------------------
    # Record parsing
    # ------------------------------------------------------------------

    def _parse_row(self, row: dict) -> ObservationCreate | None:
        """Parse a single FIRMS CSV row into an ObservationCreate."""
        try:
            lat = float(row.get("latitude", 0))
            lon = float(row.get("longitude", 0))

            if lat == 0.0 and lon == 0.0:
                return None

            # Apply confidence filter early to avoid unnecessary work
            confidence_str = (row.get("confidence") or "low").lower().strip()
            if not self._passes_confidence_filter(confidence_str):
                return None

            event_dt = self._parse_acq_datetime(
                row.get("acq_date", ""), row.get("acq_time", "0000")
            )

            bright_ti4 = _safe_float(row.get("bright_ti4"))
            bright_ti5 = _safe_float(row.get("bright_ti5"))
            frp = _safe_float(row.get("frp"))
            scan = _safe_float(row.get("scan"))
            track = _safe_float(row.get("track"))

            signal_summary = {
                "brightness_ti4_K": bright_ti4,
                "brightness_ti5_K": bright_ti5,
                "fire_radiative_power_MW": frp,
                "scan": scan,
                "track": track,
                "satellite": row.get("satellite", ""),
                "instrument": row.get("instrument", ""),
                "confidence": confidence_str,
                "daynight": row.get("daynight", ""),
                "fire_type": _safe_int(row.get("type")),
            }

            confidence = self._compute_confidence(confidence_str, frp)

            return self._make_observation(
                timestamp_start=event_dt,
                lat=lat,
                lon=lon,
                signal_summary=signal_summary,
                confidence_raw=confidence,
                metadata={
                    "satellite": row.get("satellite", ""),
                    "instrument": row.get("instrument", ""),
                    "version": row.get("version", ""),
                },
            )
        except Exception as e:
            self.logger.warning("FIRMS: failed to parse row: %s", e)
            return None

    def _passes_confidence_filter(self, confidence_str: str) -> bool:
        """Return True if the row's confidence meets the minimum threshold."""
        if self.min_confidence == "high":
            return confidence_str == "high"
        if self.min_confidence == "nominal":
            return confidence_str in ("nominal", "high")
        # "low" — accept everything
        return True

    @staticmethod
    def _parse_acq_datetime(acq_date: str, acq_time: str) -> datetime:
        """Parse FIRMS acquisition date + time into a UTC datetime.

        ``acq_date`` is ``YYYY-MM-DD``; ``acq_time`` is ``HHMM`` (zero-padded).
        """
        acq_time = (acq_time or "0000").zfill(4)
        try:
            return datetime.strptime(
                f"{acq_date} {acq_time}", "%Y-%m-%d %H%M"
            ).replace(tzinfo=timezone.utc)
        except ValueError:
            return datetime.now(timezone.utc)

    @staticmethod
    def _compute_confidence(confidence_str: str, frp: float | None) -> float:
        """Derive a 0-1 confidence score from FIRMS metadata.

        Base score from the confidence tier, with a boost for high Fire
        Radiative Power which indicates a significant thermal event.
        """
        base = {"high": 0.85, "nominal": 0.60, "low": 0.30}.get(
            confidence_str, 0.40
        )

        if frp is not None:
            if frp > 100:
                base = min(base + 0.10, 1.0)
            elif frp > 50:
                base = min(base + 0.05, 1.0)

        return round(base, 2)

    # ------------------------------------------------------------------
    # Health check
    # ------------------------------------------------------------------

    async def health_check(self) -> bool:
        """Verify the FIRMS API is reachable and the MAP_KEY is valid."""
        if not self.map_key:
            return False
        try:
            client = await self.get_client()
            url = f"{self.API_BASE}/{self.map_key}/VIIRS_SNPP_NRT/world/1"
            resp = await client.get(url, timeout=15.0)
            return resp.status_code == 200
        except Exception:
            return False


# ------------------------------------------------------------------
# Module-level helpers
# ------------------------------------------------------------------

def _safe_float(val: str | None) -> float | None:
    if not val:
        return None
    try:
        return float(val)
    except (ValueError, TypeError):
        return None


def _safe_int(val: str | None) -> int | None:
    if not val:
        return None
    try:
        return int(val)
    except (ValueError, TypeError):
        return None

"""NOAA weather and environmental data source module.

Fetches severe weather alerts from NWS (weather.gov) and earthquake events
from USGS. Used for environmental context enrichment, false-positive
filtering, and the TripleDomainCorrelation rule.

API docs:
  - https://www.weather.gov/documentation/services-web-api
  - https://earthquake.usgs.gov/fdsnws/event/1/
"""

from __future__ import annotations

import os
from datetime import datetime, timedelta, timezone

import httpx

from services.shared.schemas import ObservationCreate, SourceType
from services.sources.base import BaseSource

_SEVERITY_CONFIDENCE = {
    "Extreme": 0.90,
    "Severe": 0.70,
    "Moderate": 0.50,
    "Minor": 0.30,
}


class NOAASource(BaseSource):
    source_type = SourceType.API_NOAA
    source_name = "noaa_environmental"

    ALERTS_API = "https://api.weather.gov/alerts/active"
    USGS_EARTHQUAKE_API = "https://earthquake.usgs.gov/fdsnws/event/1/query"

    def __init__(self, config: dict | None = None):
        super().__init__(config)
        self.fetch_alerts: bool = self.config.get("fetch_alerts", True)
        self.fetch_earthquakes: bool = self.config.get("fetch_earthquakes", True)
        self.min_magnitude: float = float(
            self.config.get("min_earthquake_magnitude", 4.0)
        )

    async def fetch(self) -> list[ObservationCreate]:
        """Fetch weather alerts and/or earthquake data."""
        observations: list[ObservationCreate] = []

        if self.fetch_alerts:
            observations.extend(await self._fetch_weather_alerts())

        if self.fetch_earthquakes:
            observations.extend(await self._fetch_earthquakes())

        self.logger.info(
            "NOAA/USGS: %d environmental observations", len(observations)
        )
        return observations

    # ------------------------------------------------------------------
    # NWS weather alerts
    # ------------------------------------------------------------------

    async def _fetch_weather_alerts(self) -> list[ObservationCreate]:
        try:
            client = await self.get_client()
            resp = await client.get(
                self.ALERTS_API,
                headers={
                    "Accept": "application/geo+json",
                    "User-Agent": "(orbital-sigint, contact@example.com)",
                },
                timeout=15.0,
            )
            resp.raise_for_status()
            data = resp.json()

            observations: list[ObservationCreate] = []

            for feature in data.get("features", [])[:100]:
                props = feature.get("properties", {})
                geometry = feature.get("geometry")

                lat, lon = None, None
                if geometry and geometry.get("type") == "Point":
                    coords = geometry["coordinates"]
                    lon, lat = float(coords[0]), float(coords[1])

                if lat is None:
                    continue

                onset = props.get("onset") or props.get("sent", "")
                try:
                    dt = datetime.fromisoformat(onset.replace("Z", "+00:00"))
                except (ValueError, AttributeError):
                    dt = datetime.now(timezone.utc)

                confidence = _SEVERITY_CONFIDENCE.get(
                    props.get("severity", ""), 0.40
                )

                observations.append(
                    self._make_observation(
                        timestamp_start=dt,
                        lat=lat,
                        lon=lon,
                        signal_summary={
                            "event": props.get("event", ""),
                            "severity": props.get("severity", ""),
                            "certainty": props.get("certainty", ""),
                            "headline": (props.get("headline") or "")[:300],
                            "area": (props.get("areaDesc") or "")[:200],
                        },
                        confidence_raw=confidence,
                        metadata={
                            "alert_id": props.get("id"),
                            "event": props.get("event"),
                        },
                    )
                )

            return observations
        except Exception as exc:
            self.logger.error("Weather alerts error: %s", exc)
            return []

    # ------------------------------------------------------------------
    # USGS earthquakes
    # ------------------------------------------------------------------

    async def _fetch_earthquakes(self) -> list[ObservationCreate]:
        try:
            client = await self.get_client()
            end = datetime.now(timezone.utc)
            start = end - timedelta(days=1)

            resp = await client.get(
                self.USGS_EARTHQUAKE_API,
                params={
                    "format": "geojson",
                    "starttime": start.strftime("%Y-%m-%dT%H:%M:%S"),
                    "endtime": end.strftime("%Y-%m-%dT%H:%M:%S"),
                    "minmagnitude": self.min_magnitude,
                    "orderby": "time",
                },
                timeout=15.0,
            )
            resp.raise_for_status()
            data = resp.json()

            observations: list[ObservationCreate] = []

            for feature in data.get("features", []):
                props = feature.get("properties", {})
                coords = feature.get("geometry", {}).get("coordinates", [])
                if len(coords) < 2:
                    continue

                lon, lat = float(coords[0]), float(coords[1])
                depth_km = float(coords[2]) if len(coords) > 2 else None
                mag = float(props.get("mag", 0))

                ts_ms = props.get("time", 0)
                dt = datetime.fromtimestamp(ts_ms / 1000, tz=timezone.utc)

                observations.append(
                    self._make_observation(
                        timestamp_start=dt,
                        lat=lat,
                        lon=lon,
                        altitude_m=-depth_km * 1000 if depth_km else None,
                        signal_summary={
                            "magnitude": mag,
                            "magnitude_type": props.get("magType", ""),
                            "depth_km": depth_km,
                            "place": props.get("place", ""),
                            "event_type": props.get("type", "earthquake"),
                            "tsunami": props.get("tsunami", 0),
                        },
                        confidence_raw=min(0.5 + mag * 0.05, 0.95),
                        metadata={
                            "usgs_id": props.get("ids"),
                            "mag": mag,
                        },
                    )
                )

            return observations
        except Exception as exc:
            self.logger.error("Earthquake data error: %s", exc)
            return []

    # ------------------------------------------------------------------
    # Health check
    # ------------------------------------------------------------------

    async def health_check(self) -> bool:
        """Probe USGS earthquake API (always free, no auth)."""
        try:
            client = await self.get_client()
            resp = await client.get(
                self.USGS_EARTHQUAKE_API,
                params={"format": "geojson", "limit": 1, "minmagnitude": 7.0},
                timeout=10.0,
            )
            return resp.status_code == 200
        except Exception:
            return False

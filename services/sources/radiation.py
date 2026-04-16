"""Radiation monitoring source module.

Fetches data from Safecast (citizen-science global radiation network) and
optionally EPA RadNet (US). Monitors ambient gamma radiation levels for
anomaly detection.

Normal background: 0.05–0.2 µSv/h. Readings above 0.3 µSv/h are flagged
as elevated.

API docs: https://api.safecast.org/
"""

from __future__ import annotations

import os
from datetime import datetime, timedelta, timezone

import httpx

from services.shared.schemas import ObservationCreate, SourceType
from services.sources.base import BaseSource


class RadiationSource(BaseSource):
    source_type = SourceType.API_RADIATION
    source_name = "radiation_monitoring"

    SAFECAST_API = "https://api.safecast.org/measurements.json"

    def __init__(self, config: dict | None = None):
        super().__init__(config)
        self.days_lookback: int = int(self.config.get("days_lookback", 1))
        self.bbox: dict | None = self.config.get("bbox")

    async def fetch(self) -> list[ObservationCreate]:
        """Fetch recent radiation measurements from Safecast."""
        try:
            client = await self.get_client()

            since = (
                datetime.now(timezone.utc) - timedelta(days=self.days_lookback)
            ).strftime("%Y-%m-%dT%H:%M:%SZ")

            params: dict = {
                "order": "captured_at+desc",
                "per_page": 500,
                "since": since,
            }

            if self.bbox:
                params["latitude"] = (
                    self.bbox["lat_min"] + self.bbox["lat_max"]
                ) / 2
                params["longitude"] = (
                    self.bbox["lon_min"] + self.bbox["lon_max"]
                ) / 2
                params["distance"] = 5000  # km radius

            resp = await client.get(self.SAFECAST_API, params=params, timeout=30.0)
            resp.raise_for_status()
            data = resp.json()

            observations: list[ObservationCreate] = []
            for m in data:
                obs = self._parse_measurement(m)
                if obs is not None:
                    observations.append(obs)

            self.logger.info("Radiation: %d measurements", len(observations))
            return observations

        except Exception as exc:
            self.logger.error("Radiation source error: %s", exc)
            return []

    def _parse_measurement(self, m: dict) -> ObservationCreate | None:
        try:
            lat = m.get("latitude")
            lon = m.get("longitude")
            if lat is None or lon is None:
                return None

            value = float(m.get("value", 0))
            unit = m.get("unit", "cpm")

            captured = m.get("captured_at", "")
            try:
                dt = datetime.fromisoformat(captured.replace("Z", "+00:00"))
            except (ValueError, AttributeError):
                dt = datetime.now(timezone.utc)

            # Rough CPM → µSv/h conversion (≈120 CPM per µSv/h for common tubes)
            usv_h = value / 120.0 if unit == "cpm" else value

            is_elevated = usv_h > 0.3
            confidence = 0.7 if is_elevated else 0.4

            return self._make_observation(
                timestamp_start=dt,
                lat=float(lat),
                lon=float(lon),
                signal_summary={
                    "value": value,
                    "unit": unit,
                    "usv_per_hour": round(usv_h, 4),
                    "device_id": m.get("device_id"),
                    "height": m.get("height"),
                    "is_elevated": is_elevated,
                },
                confidence_raw=confidence,
                metadata={
                    "device_id": m.get("device_id"),
                    "measurement_id": m.get("id"),
                },
            )
        except Exception:
            return None

    async def health_check(self) -> bool:
        try:
            client = await self.get_client()
            resp = await client.get(
                self.SAFECAST_API, params={"per_page": 1}, timeout=10.0
            )
            return resp.status_code == 200
        except Exception:
            return False

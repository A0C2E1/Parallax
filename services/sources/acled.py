"""ACLED armed conflict event source module.

Fetches geocoded conflict events from the ACLED API v3.
Requires ACLED_API_KEY and ACLED_EMAIL environment variables.
Free academic access available at acleddata.com.

API docs: https://apidocs.acleddata.com/
"""

from __future__ import annotations

import asyncio
import os
from datetime import datetime, timedelta, timezone

import httpx

from services.shared.schemas import ObservationCreate, SourceType
from services.sources.base import BaseSource


class ACLEDSource(BaseSource):
    source_type = SourceType.API_ACLED
    source_name = "acled_conflict"

    API_BASE = "https://api.acleddata.com/acled/read"

    def __init__(self, config: dict | None = None):
        super().__init__(config)
        self.api_key = self.config.get("api_key") or os.environ.get("ACLED_API_KEY")
        self.email = self.config.get("email") or os.environ.get("ACLED_EMAIL")
        if not self.api_key or not self.email:
            self.logger.warning("ACLED credentials not configured. Source will be unavailable.")

        # Track last fetch timestamp for incremental updates
        self._last_fetch: datetime | None = None

        # Configurable filters
        self.regions: list[int] | None = self.config.get("regions")
        self.event_types: list[str] | None = self.config.get("event_types")
        self.days_lookback: int = self.config.get("days_lookback", 7)

    async def fetch(self) -> list[ObservationCreate]:
        """Fetch recent conflict events from ACLED API.

        ACLED API returns JSON with a ``data`` array. Each record contains:
        data_id, event_date, event_type, sub_event_type, actor1, actor2,
        interaction, country, admin1/2/3, location, latitude, longitude,
        fatalities, notes, source, source_scale, and a Unix timestamp.

        Paginates automatically (max 5 000 records per page) and respects
        ACLED rate limits (~5 req/s).
        """
        if not self.api_key or not self.email:
            self.logger.error("ACLED credentials missing. Skipping fetch.")
            return []

        try:
            client = await self.get_client()

            params: dict = {
                "key": self.api_key,
                "email": self.email,
                "event_date": self._build_date_filter(),
                "event_date_where": "BETWEEN",
                "limit": 5000,
                "page": 1,
            }

            if self.regions:
                params["region"] = "|".join(str(r) for r in self.regions)

            observations: list[ObservationCreate] = []
            total_fetched = 0

            while True:
                response = await client.get(self.API_BASE, params=params)
                response.raise_for_status()
                data = response.json()

                if not data.get("success", False) or "data" not in data:
                    self.logger.error("ACLED API error: %s", data.get("error", "unknown"))
                    break

                records = data["data"]
                if not records:
                    break

                for record in records:
                    obs = self._parse_record(record)
                    if obs is not None:
                        observations.append(obs)

                total_fetched += len(records)

                # Check if there are more pages
                count = int(data.get("count", 0))
                if total_fetched >= count or len(records) < params["limit"]:
                    break

                params["page"] += 1
                # Rate limit: ACLED allows ~5 req/s
                await asyncio.sleep(0.25)

            self._last_fetch = datetime.now(timezone.utc)
            self.logger.info(
                "ACLED: fetched %d observations from %d records",
                len(observations),
                total_fetched,
            )
            return observations

        except httpx.HTTPError as e:
            self.logger.error("ACLED HTTP error: %s", e)
            return []
        except Exception as e:
            self.logger.error("ACLED unexpected error: %s", e, exc_info=True)
            return []

    def _build_date_filter(self) -> str:
        """Build ACLED date range filter.

        Returns ``'YYYY-MM-DD|YYYY-MM-DD'`` covering either the window since
        the last fetch or the configured ``days_lookback`` on first run.
        """
        end_date = datetime.now(timezone.utc).date()
        if self._last_fetch:
            start_date = self._last_fetch.date()
        else:
            start_date = end_date - timedelta(days=self.days_lookback)
        return f"{start_date.isoformat()}|{end_date.isoformat()}"

    def _parse_record(self, record: dict) -> ObservationCreate | None:
        """Parse a single ACLED JSON record into an ObservationCreate.

        Skips records with missing/zero coordinates or unparseable dates.
        """
        try:
            lat = float(record.get("latitude", 0))
            lon = float(record.get("longitude", 0))

            # Records with (0, 0) are coded as "location unknown"
            if lat == 0.0 and lon == 0.0:
                return None

            # Parse event date (YYYY-MM-DD)
            event_date_str = record.get("event_date", "")
            try:
                event_dt = datetime.strptime(event_date_str, "%Y-%m-%d").replace(
                    tzinfo=timezone.utc
                )
            except ValueError:
                self.logger.warning("ACLED: unparseable date: %s", event_date_str)
                return None

            # Build signal_summary with conflict-specific fields
            signal_summary = {
                "data_id": record.get("data_id"),
                "event_type": record.get("event_type"),
                "sub_event_type": record.get("sub_event_type"),
                "actor1": record.get("actor1"),
                "actor2": record.get("actor2"),
                "interaction": record.get("interaction"),
                "fatalities": int(record.get("fatalities", 0)),
                "country": record.get("country"),
                "admin1": record.get("admin1"),
                "location": record.get("location"),
                "source": record.get("source"),
                "notes": (record.get("notes") or "")[:500],
            }

            # Confidence from geo precision + source scale
            source_scale = record.get("source_scale", "")
            geo_precision = int(record.get("geo_precision", 3))
            confidence = self._compute_confidence(source_scale, geo_precision)

            return self._make_observation(
                timestamp_start=event_dt,
                timestamp_end=None,
                lat=lat,
                lon=lon,
                signal_summary=signal_summary,
                confidence_raw=confidence,
                metadata={
                    "acled_data_id": record.get("data_id"),
                    "geo_precision": geo_precision,
                    "source_scale": source_scale,
                },
            )
        except Exception as e:
            self.logger.warning("ACLED: failed to parse record: %s", e)
            return None

    @staticmethod
    def _compute_confidence(source_scale: str, geo_precision: int) -> float:
        """Compute confidence score from ACLED metadata.

        ``geo_precision``: 1 = exact location, 2 = near/adjacent, 3 = admin region.
        ``source_scale``: reflects reporting granularity (e.g. "International").
        """
        if geo_precision == 1:
            base = 0.85
        elif geo_precision == 2:
            base = 0.65
        else:
            base = 0.4

        if source_scale and "international" in source_scale.lower():
            base = min(base + 0.05, 1.0)

        return round(base, 2)

    async def health_check(self) -> bool:
        """Check if the ACLED API is reachable and credentials are valid."""
        if not self.api_key or not self.email:
            return False
        try:
            client = await self.get_client()
            resp = await client.get(
                self.API_BASE,
                params={"key": self.api_key, "email": self.email, "limit": 1},
            )
            return resp.status_code == 200
        except Exception:
            return False

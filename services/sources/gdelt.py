"""GDELT global event data source module.

Fetches geocoded events from the GDELT 2.0 Events API. Free access, no API
key required. Updated every 15 minutes.

API docs: https://blog.gdeltproject.org/gdelt-2-0-our-global-world-in-realtime/
"""

from __future__ import annotations

from datetime import datetime, timezone

import httpx

from services.shared.schemas import ObservationCreate, SourceType
from services.sources.base import BaseSource

# GDELT date formats seen in the wild
_GDELT_DATE_FORMATS = [
    "%Y%m%dT%H%M%SZ",
    "%Y%m%d%H%M%S",
    "%Y-%m-%dT%H:%M:%SZ",
    "%Y-%m-%dT%H:%M:%S",
    "%Y-%m-%d %H:%M:%S",
    "%Y%m%d",
]


class GDELTSource(BaseSource):
    source_type = SourceType.API_GDELT
    source_name = "gdelt_events"

    # GDELT 2.0 GeoJSON API endpoints
    EVENTS_API = "https://api.gdeltproject.org/api/v2/geo/geo"
    DOC_API = "https://api.gdeltproject.org/api/v2/doc/doc"

    def __init__(self, config: dict | None = None):
        super().__init__(config)
        self.query_terms: list[str] = self.config.get(
            "query_terms",
            [
                "missile",
                "airstrike",
                "bombing",
                "explosion",
                "military",
                "artillery",
                "rocket",
                "drone strike",
                "conflict",
            ],
        )
        self.timespan: str = self.config.get("timespan", "15min")
        self.max_records: int = self.config.get("max_records", 250)

    async def fetch(self) -> list[ObservationCreate]:
        """Fetch events from the GDELT Geo API.

        The Geo endpoint returns a GeoJSON ``FeatureCollection``. Each feature
        carries a Point geometry and properties including headline/name, URL,
        publication date, source domain, and tone (sentiment) scores.

        Query terms are OR-joined and quoted so GDELT treats each as a phrase.
        """
        try:
            client = await self.get_client()

            query = " OR ".join(f'"{term}"' for term in self.query_terms)

            params = {
                "query": query,
                "mode": "PointData",
                "format": "GeoJSON",
                "timespan": self.timespan,
                "maxrecords": self.max_records,
                "sort": "DateDesc",
            }

            response = await client.get(self.EVENTS_API, params=params)
            response.raise_for_status()

            geojson = response.json()

            if geojson.get("type") != "FeatureCollection":
                self.logger.warning(
                    "GDELT: unexpected response type: %s", geojson.get("type")
                )
                return []

            features = geojson.get("features", [])
            observations: list[ObservationCreate] = []

            for feature in features:
                obs = self._parse_feature(feature)
                if obs is not None:
                    observations.append(obs)

            self.logger.info(
                "GDELT: fetched %d observations from %d features",
                len(observations),
                len(features),
            )
            return observations

        except httpx.HTTPError as e:
            self.logger.error("GDELT HTTP error: %s", e)
            return []
        except Exception as e:
            self.logger.error("GDELT unexpected error: %s", e, exc_info=True)
            return []

    def _parse_feature(self, feature: dict) -> ObservationCreate | None:
        """Parse a single GeoJSON feature into an ObservationCreate."""
        try:
            geometry = feature.get("geometry") or {}
            properties = feature.get("properties") or {}

            if geometry.get("type") != "Point":
                return None

            coords = geometry.get("coordinates")
            if not coords or len(coords) < 2:
                return None

            try:
                lon, lat = float(coords[0]), float(coords[1])
            except (TypeError, ValueError):
                return None

            # Reject null-island sentinel
            if lat == 0.0 and lon == 0.0:
                return None

            event_dt = self._parse_datetime(properties.get("urlpubtimedate", ""))

            tone_data = self._parse_tone(properties.get("urltone", ""))

            signal_summary: dict = {
                "name": properties.get("name", ""),
                "url": properties.get("url", ""),
                "domain": properties.get("domain", ""),
                "source_url": properties.get("sourceurl", ""),
                "tone": tone_data,
            }

            confidence = self._compute_confidence(properties)

            return self._make_observation(
                timestamp_start=event_dt,
                lat=lat,
                lon=lon,
                signal_summary=signal_summary,
                confidence_raw=confidence,
                metadata={
                    "gdelt_domain": properties.get("domain", ""),
                    "gdelt_name": properties.get("name", ""),
                },
            )
        except Exception as e:
            self.logger.warning("GDELT: failed to parse feature: %s", e)
            return None

    # ------------------------------------------------------------------
    # Internal helpers
    # ------------------------------------------------------------------

    @staticmethod
    def _parse_datetime(raw: str) -> datetime:
        """Best-effort parse of GDELT date strings.

        GDELT uses several formats across endpoints. We try each in turn
        and fall back to ``utcnow()`` if none match.
        """
        if not raw:
            return datetime.now(timezone.utc)

        cleaned = raw.strip()
        for fmt in _GDELT_DATE_FORMATS:
            try:
                return datetime.strptime(cleaned, fmt).replace(tzinfo=timezone.utc)
            except ValueError:
                continue

        return datetime.now(timezone.utc)

    @staticmethod
    def _parse_tone(tone_str: str) -> dict:
        """Parse GDELT tone CSV into a structured dict.

        GDELT ``urltone`` is comma-separated:
        tone, positive_score, negative_score, polarity,
        activity_ref_density, self_group_ref_density, word_count
        """
        if not tone_str:
            return {}

        labels = [
            "tone",
            "positive_score",
            "negative_score",
            "polarity",
            "activity_ref_density",
            "self_group_ref_density",
            "word_count",
        ]

        parts = tone_str.split(",")
        result: dict = {}
        for label, value in zip(labels, parts):
            try:
                result[label] = float(value)
            except (ValueError, TypeError):
                continue
        return result

    @staticmethod
    def _compute_confidence(properties: dict) -> float:
        """Confidence heuristic based on source domain reliability.

        Well-known wire services and international outlets score higher
        because they have editorial standards and multi-source verification.
        """
        domain = (properties.get("domain") or "").lower()

        high = {
            "reuters.com",
            "apnews.com",
            "bbc.com",
            "bbc.co.uk",
            "aljazeera.com",
            "france24.com",
            "nytimes.com",
            "washingtonpost.com",
            "theguardian.com",
            "dw.com",
        }
        medium = {
            "cnn.com",
            "foxnews.com",
            "nbcnews.com",
            "abcnews.go.com",
            "cbsnews.com",
            "sky.com",
            "independent.co.uk",
        }

        for d in high:
            if d in domain:
                return 0.75
        for d in medium:
            if d in domain:
                return 0.60

        return 0.40

    async def health_check(self) -> bool:
        """GDELT is free with no auth — just verify the API responds."""
        try:
            client = await self.get_client()
            resp = await client.get(
                self.EVENTS_API,
                params={
                    "query": "test",
                    "mode": "PointData",
                    "format": "GeoJSON",
                    "timespan": "15min",
                    "maxrecords": 1,
                },
            )
            return resp.status_code == 200
        except Exception:
            return False

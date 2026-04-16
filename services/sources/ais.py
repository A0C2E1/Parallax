"""Maritime AIS vessel tracking source module.

Uses AISStream.io WebSocket API for real-time AIS data (free API key
required). Tracks vessel positions, types, speeds, and navigational status.

Fallback: MarineTraffic or VesselFinder free tier (not implemented yet).

API docs: https://aisstream.io/documentation
"""

from __future__ import annotations

import asyncio
import json
import os
from datetime import datetime, timezone

from services.shared.schemas import ObservationCreate, SourceType
from services.sources.base import BaseSource


class AISSource(BaseSource):
    source_type = SourceType.API_AIS
    source_name = "maritime_ais"

    AISSTREAM_WS = "wss://stream.aisstream.io/v0/stream"

    def __init__(self, config: dict | None = None):
        super().__init__(config)
        self.api_key = self.config.get("api_key") or os.environ.get(
            "AISSTREAM_API_KEY"
        )
        # [[lat_min, lon_min], [lat_max, lon_max]]
        self.bbox: list[list[float]] = self.config.get(
            "bbox", [[25.0, 30.0], [42.0, 55.0]]
        )
        self._max_buffer: int = int(self.config.get("max_buffer", 500))
        self._collection_seconds: int = int(
            self.config.get("collection_seconds", 30)
        )

    async def fetch(self) -> list[ObservationCreate]:
        """Open a WebSocket, collect AIS messages for a brief window, return observations."""
        if not self.api_key:
            self.logger.warning("AISStream API key missing — AIS disabled")
            return []

        try:
            import websockets
        except ImportError:
            self.logger.error("websockets required for AIS: pip install websockets")
            return []

        try:
            subscribe = json.dumps(
                {
                    "APIKey": self.api_key,
                    "BoundingBoxes": [self.bbox],
                    "FiltersShipMMSI": [],
                    "FilterMessageTypes": ["PositionReport", "ShipStaticData"],
                }
            )

            observations: list[ObservationCreate] = []
            deadline = asyncio.get_event_loop().time() + self._collection_seconds

            async with websockets.connect(self.AISSTREAM_WS) as ws:
                await ws.send(subscribe)

                while asyncio.get_event_loop().time() < deadline:
                    try:
                        raw = await asyncio.wait_for(ws.recv(), timeout=5.0)
                        data = json.loads(raw)
                        obs = self._parse_message(data)
                        if obs is not None:
                            observations.append(obs)
                        if len(observations) >= self._max_buffer:
                            break
                    except asyncio.TimeoutError:
                        continue

            self.logger.info(
                "AIS: %d vessels in %ds", len(observations), self._collection_seconds
            )
            return observations

        except Exception as exc:
            self.logger.error("AIS error: %s", exc, exc_info=True)
            return []

    def _parse_message(self, data: dict) -> ObservationCreate | None:
        try:
            msg_type = data.get("MessageType", "")
            meta = data.get("MetaData", {})
            msg = data.get("Message", {}).get(msg_type, {})

            lat = meta.get("latitude") or msg.get("Latitude")
            lon = meta.get("longitude") or msg.get("Longitude")
            if lat is None or lon is None:
                return None

            mmsi = str(meta.get("MMSI", ""))
            ship_name = (meta.get("ShipName") or "").strip()

            return self._make_observation(
                timestamp_start=datetime.now(timezone.utc),
                lat=float(lat),
                lon=float(lon),
                signal_summary={
                    "mmsi": mmsi,
                    "ship_name": ship_name,
                    "message_type": msg_type,
                    "speed_knots": msg.get("Sog"),
                    "course_deg": msg.get("Cog"),
                    "heading_deg": msg.get("TrueHeading"),
                    "nav_status": msg.get("NavigationalStatus"),
                    "ship_type": msg.get("Type"),
                },
                confidence_raw=0.80,
                metadata={"mmsi": mmsi, "ship_name": ship_name},
            )
        except Exception as exc:
            self.logger.debug("AIS parse error: %s", exc)
            return None

    async def health_check(self) -> bool:
        return bool(self.api_key)

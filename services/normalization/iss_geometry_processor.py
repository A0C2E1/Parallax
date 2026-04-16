"""Batch processor that enriches historical events with ISS orbital geometry.

Connects the :class:`OrbitalGeometryEngine` to the database: fetches events
without ``iss_geometry``, computes the full viewing geometry via SGP4, and
writes the result back.

TLE accuracy note
~~~~~~~~~~~~~~~~~
SGP4 accuracy degrades with time from the TLE epoch. For events far from the
epoch (>30 days) the geometry is approximate. The processor tags these records
with ``tle_stale: true`` and ``tle_delta_days`` so downstream consumers can
weight them accordingly.
"""

from __future__ import annotations

import logging
from datetime import datetime, timedelta, timezone
from uuid import UUID

from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession, async_sessionmaker

from services.db.models import HistoricalReferenceEvent
from services.db.repository import (
    get_historical_events_without_iss_geometry,
    update_iss_geometry,
)
from services.normalization.orbital_geometry import OrbitalGeometryEngine

# Maximum TLE-to-event age (days) before flagging as stale
_TLE_STALE_THRESHOLD_DAYS = 30.0


class ISSGeometryProcessor:
    """Fetch, compute, and persist ISS geometry for historical events."""

    def __init__(
        self,
        db_session_factory: async_sessionmaker[AsyncSession],
        tle_line1: str | None = None,
        tle_line2: str | None = None,
    ):
        self.db_factory = db_session_factory
        self.engine = OrbitalGeometryEngine(tle_line1, tle_line2)
        self.logger = logging.getLogger("iss_geometry_processor")
        self._stats: dict[str, int] = self._empty_stats()

    # ------------------------------------------------------------------
    # Batch processing
    # ------------------------------------------------------------------

    async def process_all(self, batch_size: int = 100) -> dict[str, int]:
        """Process every historical event that lacks ``iss_geometry``.

        Works in pages of *batch_size*. Each page is committed independently
        so progress is never lost on a crash.

        Returns a stats dict: ``processed``, ``success``, ``failed``,
        ``stale_tle``.
        """
        await self._ensure_tle()
        self._stats = self._empty_stats()
        tle_epoch = self._get_tle_epoch()

        async with self.db_factory() as session:
            while True:
                events = await get_historical_events_without_iss_geometry(
                    session, limit=batch_size
                )
                if not events:
                    break

                for event in events:
                    await self._process_event(session, event, tle_epoch)

                await session.commit()
                self.logger.info("Batch complete — %s", self._stats)

        self.logger.info("ISS geometry processing complete — %s", self._stats)
        return dict(self._stats)

    # ------------------------------------------------------------------
    # Single-event processing
    # ------------------------------------------------------------------

    async def process_single(
        self,
        reference_event_id: UUID,
        force: bool = False,
    ) -> dict:
        """Compute ISS geometry for one event.

        Args:
            reference_event_id: PK of the historical event.
            force: If True, recompute even if geometry already exists.

        Returns:
            The computed (or existing) geometry dict.
        """
        await self._ensure_tle()

        async with self.db_factory() as session:
            result = await session.execute(
                select(HistoricalReferenceEvent).where(
                    HistoricalReferenceEvent.reference_event_id
                    == reference_event_id
                )
            )
            event = result.scalar_one_or_none()

            if event is None:
                raise ValueError(f"Event {reference_event_id} not found")

            if event.iss_geometry and not force:
                return event.iss_geometry

            lat, lon = _extract_coords(event)
            geometry = self.engine.compute_geometry(lat, lon, event.datetime_)

            # Tag stale TLE
            tle_epoch = self._get_tle_epoch()
            if tle_epoch is not None:
                delta_days = abs(
                    (event.datetime_ - tle_epoch).total_seconds()
                ) / 86400.0
                if delta_days > _TLE_STALE_THRESHOLD_DAYS:
                    geometry["tle_stale"] = True
                    geometry["tle_delta_days"] = round(delta_days, 1)

            await update_iss_geometry(session, reference_event_id, geometry)
            await session.commit()

            return geometry

    # ------------------------------------------------------------------
    # Internal helpers
    # ------------------------------------------------------------------

    async def _ensure_tle(self) -> None:
        """Fetch TLE from CelesTrak if no satellite is loaded yet."""
        if self.engine._satellite is None:
            self.logger.info("Fetching ISS TLE from CelesTrak …")
            await self.engine.fetch_iss_tle()

    async def _process_event(
        self,
        session: AsyncSession,
        event: HistoricalReferenceEvent,
        tle_epoch: datetime | None,
    ) -> None:
        """Compute and persist geometry for a single event."""
        self._stats["processed"] += 1

        try:
            lat, lon = _extract_coords(event)
            geometry = self.engine.compute_geometry(lat, lon, event.datetime_)

            # Flag stale TLE
            if tle_epoch is not None:
                delta_days = abs(
                    (event.datetime_ - tle_epoch).total_seconds()
                ) / 86400.0
                if delta_days > _TLE_STALE_THRESHOLD_DAYS:
                    geometry["tle_stale"] = True
                    geometry["tle_delta_days"] = round(delta_days, 1)
                    self._stats["stale_tle"] += 1

            await update_iss_geometry(
                session, event.reference_event_id, geometry
            )
            self._stats["success"] += 1

        except Exception as exc:
            self.logger.warning(
                "Failed for event %s: %s", event.reference_event_id, exc
            )
            # Write an error marker so the event is not retried forever
            await update_iss_geometry(
                session,
                event.reference_event_id,
                {"error": str(exc)},
            )
            self._stats["failed"] += 1

    def _get_tle_epoch(self) -> datetime | None:
        """Derive the TLE epoch datetime from the loaded SGP4 Satrec."""
        sat = self.engine._satellite
        if sat is None:
            return None
        jd = sat.jdsatepoch + sat.jdsatepochF
        return datetime(
            2000, 1, 1, 12, 0, 0, tzinfo=timezone.utc
        ) + timedelta(days=jd - 2_451_545.0)

    @staticmethod
    def _empty_stats() -> dict[str, int]:
        return {"processed": 0, "success": 0, "failed": 0, "stale_tle": 0}


# ======================================================================
# Coordinate extraction
# ======================================================================

def _extract_coords(
    event: HistoricalReferenceEvent,
) -> tuple[float, float]:
    """Return ``(lat, lon)`` from a historical event ORM instance.

    The ORM model stores geometry as a PostGIS column (``location``).
    We try GeoAlchemy2 ``to_shape`` first, then fall back to raw
    metadata if present.
    """
    # Try PostGIS geometry column
    if event.location is not None:
        try:
            from geoalchemy2.shape import to_shape

            point = to_shape(event.location)
            return point.y, point.x
        except Exception:
            pass

    # Fallback: check metadata for lat/lon stored during import
    meta = event.metadata_ or {}
    lat = meta.get("lat")
    lon = meta.get("lon")
    if lat is not None and lon is not None:
        return float(lat), float(lon)

    raise ValueError(
        f"No coordinates found on event {event.reference_event_id}"
    )

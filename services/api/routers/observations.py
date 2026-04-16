"""Observation endpoints — ingest and query raw observations from all sources."""

from __future__ import annotations

import logging
from datetime import datetime
from uuid import UUID

from fastapi import APIRouter, Depends, HTTPException, Query, Request, WebSocket, WebSocketDisconnect
from fastapi.responses import JSONResponse
from sqlalchemy.ext.asyncio import AsyncSession

from services.api.auth import Role, get_current_user, require_role
from services.api.cache import cached_endpoint
from services.api.deps import get_db, get_redis
from services.db import repository as repo
from services.shared.schemas import ObservationCreate, ObservationRead, SourceType

logger = logging.getLogger(__name__)
router = APIRouter(prefix="/api/v1/observations", tags=["observations"])


def _orm_to_read(obs) -> ObservationRead:
    """Convert an ORM Observation to an ObservationRead Pydantic model."""
    return ObservationRead(
        observation_id=obs.observation_id,
        source_type=obs.source_type,
        source_name=obs.source_name,
        timestamp_start=obs.timestamp_start,
        timestamp_end=obs.timestamp_end,
        lat=obs.lat,
        lon=obs.lon,
        altitude_m=obs.altitude_m,
        raw_payload_ref=obs.raw_payload_ref,
        signal_summary=obs.signal_summary,
        confidence_raw=obs.confidence_raw,
        metadata=obs.metadata_,
        sweep_id=obs.sweep_id,
        ingested_at=obs.ingested_at,
    )


@router.get("/", response_model=list[ObservationRead],
            summary="List observations",
            description="Query observations with optional filters. Supports filtering by source type, "
                        "time range, geographic bounding box, and sweep ID. Returns newest first. "
                        "Use X-Total-Count response header for pagination.")
@cached_endpoint(ttl_seconds=15)
async def list_observations(
    request: Request,
    _user: dict = Depends(get_current_user),
    source_type: SourceType | None = Query(None, description="Filter by source type (e.g. api_acled, wifi_csi, sdr_hackrf)"),
    time_start: datetime | None = Query(None, description="Start time filter (ISO 8601, e.g. 2024-01-01T00:00:00Z)"),
    time_end: datetime | None = Query(None, description="End time filter (ISO 8601)"),
    min_lat: float | None = Query(None, description="Bounding box: south latitude (-90 to 90)"),
    max_lat: float | None = Query(None, description="Bounding box: north latitude (-90 to 90)"),
    min_lon: float | None = Query(None, description="Bounding box: west longitude (-180 to 180)"),
    max_lon: float | None = Query(None, description="Bounding box: east longitude (-180 to 180)"),
    sweep_id: str | None = Query(None, description="Filter by sweep cycle ID"),
    limit: int = Query(500, ge=1, le=5000, description="Maximum results to return"),
    offset: int = Query(0, ge=0, description="Pagination offset"),
    db: AsyncSession = Depends(get_db),
):
    bbox = None
    if all(v is not None for v in [min_lon, min_lat, max_lon, max_lat]):
        bbox = (min_lon, min_lat, max_lon, max_lat)

    source_val = source_type.value if source_type else None

    rows = await repo.get_observations(
        db,
        source_type=source_val,
        time_start=time_start,
        time_end=time_end,
        bbox=bbox,
        sweep_id=sweep_id,
        limit=limit,
        offset=offset,
    )

    total = await repo.count_observations(db, source_type=source_val, sweep_id=sweep_id)

    result = [_orm_to_read(r) for r in rows]

    return JSONResponse(
        content=[r.model_dump(mode="json") for r in result],
        headers={"X-Total-Count": str(total)},
    )


@router.get("/{observation_id}", response_model=ObservationRead,
            summary="Get observation by ID",
            responses={404: {"description": "Observation not found"}})
async def get_observation(
    observation_id: UUID,
    _user: dict = Depends(get_current_user),
    db: AsyncSession = Depends(get_db),
) -> ObservationRead:
    """Retrieve a single observation by UUID with full signal_summary and metadata."""
    obs = await repo.get_observation_by_id(db, observation_id)
    if obs is None:
        raise HTTPException(status_code=404, detail="Observation not found")
    return _orm_to_read(obs)


@router.post("/", response_model=ObservationRead, status_code=201,
             summary="Create observation",
             description="Ingest a new observation. Typically used by the Rust ingestion service "
                         "or for manual data injection during testing.")
async def create_observation(
    body: ObservationCreate,
    _user: dict = Depends(require_role(Role.OPERATOR)),
    db: AsyncSession = Depends(get_db),
) -> ObservationRead:
    oid = await repo.insert_observation(db, body)
    obs = await repo.get_observation_by_id(db, oid)
    return _orm_to_read(obs)


@router.websocket("/stream")
async def observation_stream(ws: WebSocket) -> None:
    """WebSocket endpoint for live observation feed.

    Subscribes to Redis pub/sub channel ``observations:live`` and forwards
    each message to the connected client. Supports optional ``source_type``
    query param for filtering.
    """
    await ws.accept()

    source_filter = ws.query_params.get("source_type")

    try:
        r = await get_redis()
        pubsub = r.pubsub()
        await pubsub.subscribe("observations:live")

        async for message in pubsub.listen():
            if message["type"] != "message":
                continue

            try:
                import json
                data = json.loads(message["data"])

                # Apply source_type filter if provided
                if source_filter and data.get("source_type") != source_filter:
                    continue

                await ws.send_json(data)
            except Exception:
                continue

    except WebSocketDisconnect:
        pass
    except Exception as exc:
        logger.warning("WebSocket stream error: %s", exc)
    finally:
        try:
            await pubsub.unsubscribe("observations:live")
        except Exception:
            pass

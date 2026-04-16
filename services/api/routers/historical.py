"""Historical reference event endpoints — ground truth dataset for model training."""

from __future__ import annotations

import logging
import tempfile
from datetime import datetime
from pathlib import Path
from uuid import UUID

from fastapi import APIRouter, Depends, File, Form, HTTPException, Query, UploadFile
from pydantic import BaseModel
from sqlalchemy.ext.asyncio import AsyncSession

from services.api.deps import get_db
from services.db import repository as repo
from services.shared.schemas import CertaintyGrade, HistoricalReferenceEventCreate

logger = logging.getLogger(__name__)
router = APIRouter(prefix="/api/v1/historical", tags=["historical"])


class HistoricalReferenceEventRead(HistoricalReferenceEventCreate):
    reference_event_id: UUID
    model_config = {"from_attributes": True}


class ImportJobStatus(BaseModel):
    job_id: str
    status: str
    records_imported: int = 0
    records_skipped: int = 0
    duplicates: int = 0


def _orm_to_read(evt) -> HistoricalReferenceEventRead:
    """Convert ORM HistoricalReferenceEvent to Pydantic read model."""
    return HistoricalReferenceEventRead(
        reference_event_id=evt.reference_event_id,
        event_label=evt.event_label,
        datetime=evt.datetime_,
        lat=0.0,  # extracted from PostGIS or metadata below
        lon=0.0,
        event_class=evt.event_class,
        target_class=evt.target_class,
        weapon_class=evt.weapon_class,
        source_provenance=evt.source_provenance,
        certainty_grade=evt.certainty_grade,
        iss_geometry=evt.iss_geometry,
        metadata=evt.metadata_,
    )


def _extract_coords(evt, read: HistoricalReferenceEventRead) -> HistoricalReferenceEventRead:
    """Try to extract lat/lon from PostGIS geometry or metadata."""
    try:
        if evt.location is not None:
            from geoalchemy2.shape import to_shape
            point = to_shape(evt.location)
            read.lat = point.y
            read.lon = point.x
            return read
    except Exception:
        pass

    meta = evt.metadata_ or {}
    if "lat" in meta and "lon" in meta:
        read.lat = float(meta["lat"])
        read.lon = float(meta["lon"])

    return read


@router.get("/", response_model=list[HistoricalReferenceEventRead],
            summary="List historical events",
            description="Query ground truth reference events for training and evaluation. "
                        "Filter by event class, time range, geography, source provenance, "
                        "ISS geometry presence, or certainty grade.")
async def list_historical_events(
    event_class: str | None = Query(None, description="Event class (e.g. airstrike, shelling, explosion)"),
    time_start: datetime | None = Query(None, description="Events after this date (ISO 8601)"),
    time_end: datetime | None = Query(None, description="Events before this date (ISO 8601)"),
    min_lat: float | None = Query(None, description="Bounding box: south latitude"),
    max_lat: float | None = Query(None, description="Bounding box: north latitude"),
    min_lon: float | None = Query(None, description="Bounding box: west longitude"),
    max_lon: float | None = Query(None, description="Bounding box: east longitude"),
    source_provenance: str | None = Query(None, description="Dataset origin (e.g. acled_ukraine, kaggle_missile)"),
    has_geometry: bool | None = Query(None, description="Filter to events with ISS observability geometry"),
    certainty_grade: CertaintyGrade | None = Query(None, description="Certainty: confirmed, probable, reported, unverified"),
    limit: int = Query(100, ge=1, le=5000, description="Maximum results"),
    offset: int = Query(0, ge=0, description="Pagination offset"),
    db: AsyncSession = Depends(get_db),
) -> list[HistoricalReferenceEventRead]:
    bbox = None
    if all(v is not None for v in [min_lon, min_lat, max_lon, max_lat]):
        bbox = (min_lon, min_lat, max_lon, max_lat)

    rows = await repo.get_historical_events(
        db,
        event_class=event_class,
        time_start=time_start,
        time_end=time_end,
        bbox=bbox,
        source_provenance=source_provenance,
        has_iss_geometry=has_geometry,
        limit=limit,
        offset=offset,
    )

    result = []
    for row in rows:
        read = _orm_to_read(row)
        read = _extract_coords(row, read)
        result.append(read)

    return result


@router.get("/{reference_event_id}", response_model=HistoricalReferenceEventRead,
            summary="Get historical event by ID",
            description="Single historical event with full ISS geometry (slant range, elevation, footprint, observability score).",
            responses={404: {"description": "Historical event not found"}})
async def get_historical_event(
    reference_event_id: UUID,
    db: AsyncSession = Depends(get_db),
) -> HistoricalReferenceEventRead:
    from sqlalchemy import select
    from services.db.models import HistoricalReferenceEvent

    result = await db.execute(
        select(HistoricalReferenceEvent).where(
            HistoricalReferenceEvent.reference_event_id == reference_event_id
        )
    )
    evt = result.scalar_one_or_none()
    if evt is None:
        raise HTTPException(status_code=404, detail="Historical event not found")

    read = _orm_to_read(evt)
    read = _extract_coords(evt, read)
    return read


@router.post("/import", response_model=ImportJobStatus, status_code=202,
             summary="Import historical dataset",
             description="Upload and import a historical dataset (CSV/JSON). Supports ACLED, Kaggle missile, SIPRI, and generic CSV formats.")
async def import_historical(
    file: UploadFile = File(...),
    format_type: str = Form(..., description="acled_csv | kaggle_missile | sipri | generic_csv"),
    source_provenance: str = Form(...),
    certainty: str = Form("reported"),
    db: AsyncSession = Depends(get_db),
) -> ImportJobStatus:
    """Import a historical dataset from an uploaded CSV/JSON file."""
    from services.sources.historical_etl import HistoricalETL

    # Save uploaded file to temp location
    suffix = Path(file.filename or "upload").suffix
    with tempfile.NamedTemporaryFile(delete=False, suffix=suffix) as tmp:
        content = await file.read()
        tmp.write(content)
        tmp_path = tmp.name

    try:
        etl = HistoricalETL()
        events, skipped = etl.import_file(
            file_path=tmp_path,
            format_type=format_type,
            source_provenance=source_provenance,
            default_certainty=certainty,
        )

        imported = 0
        duplicates = 0
        batch_size = 500

        for i in range(0, len(events), batch_size):
            batch = events[i : i + batch_size]
            count = await repo.insert_historical_events_batch(db, batch)
            imported += count
            duplicates += len(batch) - count

        return ImportJobStatus(
            job_id=f"import-{source_provenance}",
            status="completed",
            records_imported=imported,
            records_skipped=skipped,
            duplicates=duplicates,
        )

    except ValueError as exc:
        raise HTTPException(status_code=400, detail=str(exc))
    except Exception as exc:
        logger.error("Import failed: %s", exc, exc_info=True)
        raise HTTPException(status_code=500, detail=f"Import failed: {exc}")
    finally:
        Path(tmp_path).unlink(missing_ok=True)

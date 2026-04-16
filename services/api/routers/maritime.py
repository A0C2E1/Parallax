"""Maritime vessel tracking endpoints — AIS vessel tracks, anomalies, and statistics."""

from __future__ import annotations

from fastapi import APIRouter, Query
from fastapi.responses import JSONResponse

router = APIRouter(prefix="/api/v1/maritime", tags=["maritime"])


def _get_tracker():
    from services.sources.vessel_tracker import get_vessel_tracker
    return get_vessel_tracker()


@router.get("/tracks",
            summary="Vessel track GeoJSON",
            description="All tracked vessels as GeoJSON: route LineStrings and current position Points. "
                        "Point features include heading for icon rotation and ship type category.")
async def vessel_tracks():
    tracker = _get_tracker()
    geojson = tracker.get_all_tracks_geojson()
    return JSONResponse(
        content=geojson,
        headers={
            "Content-Type": "application/geo+json",
            "X-Feature-Count": str(len(geojson.get("features", []))),
        },
    )


@router.get("/stats",
            summary="Vessel tracker statistics",
            description="Active vessel count, type breakdown, moving vs stationary.")
async def vessel_stats():
    return _get_tracker().get_stats()


@router.get("/anomalies",
            summary="Recent vessel anomalies",
            description="Sudden stops, speed spikes, position jumps.")
async def vessel_anomalies(
    limit: int = Query(50, ge=1, le=200, description="Maximum anomalies"),
):
    return _get_tracker().get_recent_anomalies(limit=limit)

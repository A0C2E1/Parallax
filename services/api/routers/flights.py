"""Flight tracking endpoints — ADS-B aircraft trails, anomalies, and statistics."""

from __future__ import annotations

from fastapi import APIRouter, Query
from fastapi.responses import JSONResponse

router = APIRouter(prefix="/api/v1/flights", tags=["flights"])


def _get_tracker():
    from services.sources.flight_tracker import get_flight_tracker
    return get_flight_tracker()


@router.get("/tracks",
            summary="Aircraft track GeoJSON",
            description="All tracked aircraft as GeoJSON: trail LineStrings and current position Points. "
                        "Point features include heading for icon rotation, military/emergency flags.")
async def flight_tracks():
    """Aircraft tracks as GeoJSON FeatureCollection."""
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
            summary="Flight tracker statistics",
            description="Active aircraft count, military/emergency detection, airborne vs grounded.")
async def flight_stats():
    """Flight tracker summary statistics."""
    return _get_tracker().get_stats()


@router.get("/anomalies",
            summary="Recent flight anomalies",
            description="Altitude jumps, speed anomalies, holding patterns, and emergency squawks.")
async def flight_anomalies(
    limit: int = Query(50, ge=1, le=200, description="Maximum anomalies to return"),
):
    """Recent detected flight anomalies."""
    return _get_tracker().get_recent_anomalies(limit=limit)

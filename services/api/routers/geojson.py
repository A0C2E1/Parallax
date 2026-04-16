"""GeoJSON endpoints — pre-formatted spatial data for the map frontend.

These are the hot path between database and dashboard. They return GeoJSON
FeatureCollections directly, using raw SQL to build geometry server-side and
avoid ORM serialisation overhead.
"""

from __future__ import annotations

import logging
import time
from datetime import datetime, timedelta, timezone

from fastapi import APIRouter, Depends, Query, Request
from fastapi.responses import JSONResponse
from sqlalchemy import text
from sqlalchemy.ext.asyncio import AsyncSession

from services.api.cache import cached_endpoint
from services.api.deps import get_db

logger = logging.getLogger("geojson")
router = APIRouter(prefix="/api/v1/geojson", tags=["geojson"])

_GEO_HEADERS = {
    "Content-Type": "application/geo+json",
    "Cache-Control": "max-age=30",
}


def _geo_response(geojson: dict, feature_count: int, query_ms: float) -> JSONResponse:
    """Standard GeoJSON response with performance headers."""
    return JSONResponse(
        content=geojson,
        headers={
            **_GEO_HEADERS,
            "X-Feature-Count": str(feature_count),
            "X-Query-Ms": f"{query_ms:.1f}",
        },
    )


# ======================================================================
# GET /observations
# ======================================================================

@router.get("/observations", summary="Observations GeoJSON",
            description="Observations as GeoJSON FeatureCollection with Point geometries. "
                        "Server-side SQL construction for minimal latency. "
                        "Headers: X-Feature-Count, X-Query-Ms.")
@cached_endpoint(ttl_seconds=30)
async def geojson_observations(
    request: Request,
    source_types: str | None = Query(None, description="Comma-separated source types (e.g. api_acled,api_firms)"),
    time_start: datetime | None = Query(None, description="Start time (ISO 8601)"),
    time_end: datetime | None = Query(None, description="End time (ISO 8601)"),
    bbox: str | None = Query(None, description="Bounding box: min_lon,min_lat,max_lon,max_lat"),
    limit: int = Query(2000, ge=1, le=10000, description="Max features"),
    db: AsyncSession = Depends(get_db),
) -> JSONResponse:
    t0 = time.monotonic()

    wheres = ["lat IS NOT NULL", "lon IS NOT NULL"]
    params: dict = {"lim": limit}

    if source_types:
        types = [s.strip() for s in source_types.split(",") if s.strip()]
        wheres.append("source_type = ANY(:source_types)")
        params["source_types"] = types

    if time_start:
        wheres.append("timestamp_start >= :t_start")
        params["t_start"] = time_start

    if time_end:
        wheres.append("timestamp_start <= :t_end")
        params["t_end"] = time_end

    if bbox:
        parts = [float(x) for x in bbox.split(",")]
        if len(parts) == 4:
            min_lon, min_lat, max_lon, max_lat = parts
            wheres.append("lon >= :min_lon AND lon <= :max_lon AND lat >= :min_lat AND lat <= :max_lat")
            params.update(min_lon=min_lon, min_lat=min_lat, max_lon=max_lon, max_lat=max_lat)

    where_clause = " AND ".join(wheres)

    sql = text(f"""
        SELECT json_build_object(
            'type', 'FeatureCollection',
            'features', COALESCE(json_agg(f), '[]'::json)
        )
        FROM (
            SELECT json_build_object(
                'type', 'Feature',
                'geometry', json_build_object(
                    'type', 'Point',
                    'coordinates', json_build_array(lon, lat)
                ),
                'properties', json_build_object(
                    'observation_id', observation_id,
                    'source_type', source_type,
                    'source_name', source_name,
                    'timestamp_start', timestamp_start,
                    'confidence_raw', confidence_raw,
                    'sweep_id', sweep_id
                )
            ) AS f
            FROM observations
            WHERE {where_clause}
            ORDER BY timestamp_start DESC
            LIMIT :lim
        ) sub
    """)

    result = await db.execute(sql, params)
    geojson = result.scalar_one()

    elapsed = (time.monotonic() - t0) * 1000
    count = len(geojson.get("features", []))
    logger.debug("geojson/observations: %d features in %.1fms", count, elapsed)

    return _geo_response(geojson, count, elapsed)


# ======================================================================
# GET /events
# ======================================================================

@router.get("/events", summary="Events GeoJSON",
            description="Candidate events as GeoJSON with PostGIS geometry and alert-tier marker colors.")
@cached_endpoint(ttl_seconds=30)
async def geojson_events(
    request: Request,
    alert_tier: str | None = Query(None),
    status: str | None = Query(None),
    confidence_min: float | None = Query(None, ge=0.0, le=1.0),
    time_start: datetime | None = Query(None),
    time_end: datetime | None = Query(None),
    limit: int = Query(500, ge=1, le=5000),
    db: AsyncSession = Depends(get_db),
) -> JSONResponse:
    """Candidate events as GeoJSON with alert-tier colour hints."""
    t0 = time.monotonic()

    wheres = ["1=1"]
    params: dict = {"lim": limit}

    if alert_tier:
        wheres.append("alert_tier = :tier")
        params["tier"] = alert_tier
    if status:
        wheres.append("status = :status")
        params["status"] = status
    if confidence_min is not None:
        wheres.append("confidence_score >= :conf_min")
        params["conf_min"] = confidence_min
    if time_start:
        wheres.append("time_window_start >= :t_start")
        params["t_start"] = time_start
    if time_end:
        wheres.append("time_window_start <= :t_end")
        params["t_end"] = time_end

    where_clause = " AND ".join(wheres)

    sql = text(f"""
        SELECT json_build_object(
            'type', 'FeatureCollection',
            'features', COALESCE(json_agg(f), '[]'::json)
        )
        FROM (
            SELECT json_build_object(
                'type', 'Feature',
                'geometry', CASE
                    WHEN location_estimate IS NOT NULL
                    THEN ST_AsGeoJSON(location_estimate)::json
                    ELSE NULL
                END,
                'properties', json_build_object(
                    'event_id', event_id,
                    'event_type_candidate', event_type_candidate,
                    'alert_tier', alert_tier,
                    'confidence_score', confidence_score,
                    'source_count', source_count,
                    'domain_count', domain_count,
                    'time_window_start', time_window_start,
                    'time_window_end', time_window_end,
                    'status', status,
                    'explanation_summary', explanation_summary,
                    'marker_color', CASE alert_tier
                        WHEN 'flash' THEN '#ef4444'
                        WHEN 'priority' THEN '#f59e0b'
                        ELSE '#3b82f6'
                    END
                )
            ) AS f
            FROM candidate_events
            WHERE {where_clause}
            ORDER BY created_at DESC
            LIMIT :lim
        ) sub
    """)

    result = await db.execute(sql, params)
    geojson = result.scalar_one()

    elapsed = (time.monotonic() - t0) * 1000
    count = len(geojson.get("features", []))
    logger.debug("geojson/events: %d features in %.1fms", count, elapsed)

    return _geo_response(geojson, count, elapsed)


# ======================================================================
# GET /historical
# ======================================================================

@router.get("/historical", summary="Historical events GeoJSON",
            description="Historical reference events with ISS observability-score color coding (green >=0.7, yellow >=0.4, red <0.4).")
@cached_endpoint(ttl_seconds=300)
async def geojson_historical(
    request: Request,
    event_class: str | None = Query(None),
    source_provenance: str | None = Query(None),
    time_start: datetime | None = Query(None),
    time_end: datetime | None = Query(None),
    limit: int = Query(2000, ge=1, le=10000),
    db: AsyncSession = Depends(get_db),
) -> JSONResponse:
    """Historical events as GeoJSON with observability-score colour hints."""
    t0 = time.monotonic()

    wheres = ["location IS NOT NULL"]
    params: dict = {"lim": limit}

    if event_class:
        wheres.append("event_class = :ec")
        params["ec"] = event_class
    if source_provenance:
        wheres.append("source_provenance = :sp")
        params["sp"] = source_provenance
    if time_start:
        wheres.append("datetime >= :t_start")
        params["t_start"] = time_start
    if time_end:
        wheres.append("datetime <= :t_end")
        params["t_end"] = time_end

    where_clause = " AND ".join(wheres)

    sql = text(f"""
        SELECT json_build_object(
            'type', 'FeatureCollection',
            'features', COALESCE(json_agg(f), '[]'::json)
        )
        FROM (
            SELECT json_build_object(
                'type', 'Feature',
                'geometry', ST_AsGeoJSON(location)::json,
                'properties', json_build_object(
                    'reference_event_id', reference_event_id,
                    'event_label', event_label,
                    'event_class', event_class,
                    'weapon_class', weapon_class,
                    'target_class', target_class,
                    'certainty_grade', certainty_grade,
                    'datetime', datetime,
                    'source_provenance', source_provenance,
                    'observability_score', COALESCE(
                        (iss_geometry->>'observability_score')::float, 0
                    ),
                    'marker_color', CASE
                        WHEN (iss_geometry->>'observability_score')::float >= 0.7 THEN '#22c55e'
                        WHEN (iss_geometry->>'observability_score')::float >= 0.4 THEN '#f59e0b'
                        ELSE '#ef4444'
                    END
                )
            ) AS f
            FROM historical_reference_events
            WHERE {where_clause}
            ORDER BY datetime DESC
            LIMIT :lim
        ) sub
    """)

    result = await db.execute(sql, params)
    geojson = result.scalar_one()

    elapsed = (time.monotonic() - t0) * 1000
    count = len(geojson.get("features", []))
    logger.debug("geojson/historical: %d features in %.1fms", count, elapsed)

    return _geo_response(geojson, count, elapsed)


# ======================================================================
# GET /iss-track
# ======================================================================

@router.get("/iss-track", summary="ISS ground track GeoJSON",
            description="ISS orbital ground track as LineString segments (split at antimeridian) plus current position Point. "
                        "Defaults to 90 min past + 90 min future.")
@cached_endpoint(ttl_seconds=60)
async def geojson_iss_track(
    request: Request,
    time_start: datetime | None = Query(None),
    time_end: datetime | None = Query(None),
    db: AsyncSession = Depends(get_db),
) -> JSONResponse:
    """ISS ground track as GeoJSON LineString + current position Point.

    Handles antimeridian crossing by splitting the track into segments
    where longitude jumps > 180°.
    """
    t0 = time.monotonic()

    if time_start is None:
        time_start = datetime.now(timezone.utc) - timedelta(minutes=90)
    if time_end is None:
        time_end = datetime.now(timezone.utc) + timedelta(minutes=90)

    sql = text("""
        SELECT observation_id, lat, lon, altitude_m, timestamp_start,
               signal_summary->>'object_name' AS object_name,
               signal_summary->>'velocity_km_s' AS velocity
        FROM observations
        WHERE source_type = 'iss_ephemeris'
          AND lat IS NOT NULL AND lon IS NOT NULL
          AND timestamp_start >= :t_start
          AND timestamp_start <= :t_end
        ORDER BY timestamp_start ASC
    """)

    result = await db.execute(sql, {"t_start": time_start, "t_end": time_end})
    rows = result.mappings().all()

    # Build track segments (split at antimeridian)
    segments: list[list[list[float]]] = []
    current_segment: list[list[float]] = []

    for row in rows:
        coord = [float(row["lon"]), float(row["lat"])]
        if current_segment and abs(coord[0] - current_segment[-1][0]) > 180:
            if len(current_segment) >= 2:
                segments.append(current_segment)
            current_segment = []
        current_segment.append(coord)

    if len(current_segment) >= 2:
        segments.append(current_segment)

    features = []

    # Track line(s)
    for seg in segments:
        features.append({
            "type": "Feature",
            "geometry": {"type": "LineString", "coordinates": seg},
            "properties": {"layer": "track"},
        })

    # Current position (latest point)
    if rows:
        latest = rows[-1]
        features.append({
            "type": "Feature",
            "geometry": {
                "type": "Point",
                "coordinates": [float(latest["lon"]), float(latest["lat"])],
            },
            "properties": {
                "layer": "position",
                "object_name": latest["object_name"] or "ISS",
                "altitude_km": round(float(latest["altitude_m"] or 0) / 1000, 1),
                "velocity_km_s": latest["velocity"],
                "timestamp": str(latest["timestamp_start"]),
            },
        })

    geojson = {"type": "FeatureCollection", "features": features}

    elapsed = (time.monotonic() - t0) * 1000
    logger.debug("geojson/iss-track: %d features in %.1fms", len(features), elapsed)

    return _geo_response(geojson, len(features), elapsed)


# ======================================================================
# GET /heatmap/thermal
# ======================================================================

@router.get("/heatmap/thermal", summary="Thermal heatmap GeoJSON",
            description="NASA FIRMS thermal detections with FRP-weighted intensity for MapLibre heatmap rendering.")
@cached_endpoint(ttl_seconds=30)
async def geojson_thermal_heatmap(
    request: Request,
    time_start: datetime | None = Query(None),
    time_end: datetime | None = Query(None),
    limit: int = Query(5000, ge=1, le=20000),
    db: AsyncSession = Depends(get_db),
) -> JSONResponse:
    """FIRMS thermal detections as GeoJSON with FRP weight for heatmap rendering."""
    t0 = time.monotonic()

    wheres = ["source_type = 'api_firms'", "lat IS NOT NULL", "lon IS NOT NULL"]
    params: dict = {"lim": limit}

    if time_start:
        wheres.append("timestamp_start >= :t_start")
        params["t_start"] = time_start
    if time_end:
        wheres.append("timestamp_start <= :t_end")
        params["t_end"] = time_end

    where_clause = " AND ".join(wheres)

    sql = text(f"""
        SELECT json_build_object(
            'type', 'FeatureCollection',
            'features', COALESCE(json_agg(f), '[]'::json)
        )
        FROM (
            SELECT json_build_object(
                'type', 'Feature',
                'geometry', json_build_object(
                    'type', 'Point',
                    'coordinates', json_build_array(lon, lat)
                ),
                'properties', json_build_object(
                    'observation_id', observation_id,
                    'frp', COALESCE(
                        (signal_summary->>'fire_radiative_power_MW')::float, 10
                    ),
                    'brightness', (signal_summary->>'brightness_ti4_K')::float,
                    'confidence', signal_summary->>'confidence',
                    'daynight', signal_summary->>'daynight',
                    'timestamp', timestamp_start,
                    'weight', LEAST(
                        COALESCE((signal_summary->>'fire_radiative_power_MW')::float, 10) / 200.0,
                        1.0
                    )
                )
            ) AS f
            FROM observations
            WHERE {where_clause}
            ORDER BY timestamp_start DESC
            LIMIT :lim
        ) sub
    """)

    result = await db.execute(sql, params)
    geojson = result.scalar_one()

    elapsed = (time.monotonic() - t0) * 1000
    count = len(geojson.get("features", []))
    logger.debug("geojson/thermal: %d features in %.1fms", count, elapsed)

    return _geo_response(geojson, count, elapsed)


# ======================================================================
# GET /jamming
# ======================================================================

@router.get("/jamming", summary="GPS jamming zones GeoJSON",
            description="GPS jamming/spoofing zones derived from ADS-B navigation anomalies. "
                        "Each feature is a grid cell center point with degradation_ratio (0-1).")
@cached_endpoint(ttl_seconds=30)
async def geojson_jamming(
    request: Request,
    time_start: datetime | None = Query(None, description="Start time (ISO 8601)"),
    time_end: datetime | None = Query(None, description="End time (ISO 8601)"),
    limit: int = Query(500, ge=1, le=5000, description="Max features"),
    db: AsyncSession = Depends(get_db),
) -> JSONResponse:
    """GPS jamming zones as GeoJSON heatmap data."""
    t0 = time.monotonic()

    wheres = ["source_type = 'api_gps_jamming'", "lat IS NOT NULL", "lon IS NOT NULL"]
    params: dict = {"lim": limit}

    if time_start:
        wheres.append("timestamp_start >= :t_start")
        params["t_start"] = time_start
    if time_end:
        wheres.append("timestamp_start <= :t_end")
        params["t_end"] = time_end

    where_clause = " AND ".join(wheres)

    sql = text(f"""
        SELECT json_build_object(
            'type', 'FeatureCollection',
            'features', COALESCE(json_agg(f), '[]'::json)
        )
        FROM (
            SELECT json_build_object(
                'type', 'Feature',
                'geometry', json_build_object(
                    'type', 'Point',
                    'coordinates', json_build_array(lon, lat)
                ),
                'properties', json_build_object(
                    'observation_id', observation_id,
                    'degradation_ratio', COALESCE(
                        (signal_summary->>'degradation_ratio')::float, 0.5
                    ),
                    'total_aircraft', COALESCE(
                        (signal_summary->>'total_aircraft')::int, 0
                    ),
                    'degraded_aircraft', COALESCE(
                        (signal_summary->>'degraded_aircraft')::int, 0
                    ),
                    'grid_cell', signal_summary->>'grid_cell',
                    'timestamp', timestamp_start
                )
            ) AS f
            FROM observations
            WHERE {where_clause}
            ORDER BY timestamp_start DESC
            LIMIT :lim
        ) sub
    """)

    result = await db.execute(sql, params)
    geojson = result.scalar_one()

    elapsed = (time.monotonic() - t0) * 1000
    count = len(geojson.get("features", []))
    logger.debug("geojson/jamming: %d features in %.1fms", count, elapsed)

    return _geo_response(geojson, count, elapsed)

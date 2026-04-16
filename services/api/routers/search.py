"""Global search endpoint — full-text search across events, observations, and historical data."""

from __future__ import annotations

import logging
from datetime import datetime

from fastapi import APIRouter, Depends, Query
from pydantic import BaseModel
from sqlalchemy import text
from sqlalchemy.ext.asyncio import AsyncSession

from services.api.auth import get_current_user
from services.api.deps import get_db

logger = logging.getLogger(__name__)
router = APIRouter(prefix="/api/v1/search", tags=["search"])


class SearchResult(BaseModel):
    type: str  # "event", "observation", "historical"
    id: str
    title: str
    snippet: str = ""
    lat: float | None = None
    lon: float | None = None
    timestamp: str | None = None
    confidence: float | None = None
    alert_tier: str | None = None
    source_type: str | None = None


@router.get("/", response_model=list[SearchResult],
            summary="Global search",
            description="Full-text search across candidate events, observations, and historical events. "
                        "Uses PostgreSQL text matching for fast results. Returns unified result list "
                        "ranked by relevance.")
async def global_search(
    q: str = Query(..., min_length=2, description="Search query (min 2 characters)"),
    types: str | None = Query(None, description="Comma-separated: events,observations,historical"),
    limit: int = Query(20, ge=1, le=100, description="Maximum results"),
    _user: dict = Depends(get_current_user),
    db: AsyncSession = Depends(get_db),
) -> list[SearchResult]:
    if not q or len(q.strip()) < 2:
        return []

    # Parse which types to search
    search_types = set()
    if types:
        search_types = {t.strip().lower() for t in types.split(",")}
    else:
        search_types = {"events", "observations", "historical"}

    # Sanitize query for LIKE pattern
    safe_q = q.strip().replace("%", "").replace("_", "")
    like_pattern = f"%{safe_q}%"
    params = {"q": like_pattern, "lim": limit}

    results = []

    # Search candidate events
    if "events" in search_types:
        event_sql = text("""
            SELECT
                'event' AS type,
                event_id::text AS id,
                event_type_candidate AS title,
                COALESCE(explanation_summary, '') AS snippet,
                NULL::float AS lat,
                NULL::float AS lon,
                time_window_start::text AS timestamp,
                confidence_score AS confidence,
                alert_tier,
                NULL AS source_type
            FROM candidate_events
            WHERE event_type_candidate ILIKE :q
               OR explanation_summary ILIKE :q
               OR model_version ILIKE :q
            ORDER BY created_at DESC
            LIMIT :lim
        """)
        rows = await db.execute(event_sql, params)
        for row in rows.mappings():
            results.append(SearchResult(**row))

    # Search observations
    if "observations" in search_types:
        obs_sql = text("""
            SELECT
                'observation' AS type,
                observation_id::text AS id,
                source_name AS title,
                COALESCE(source_type, '') AS snippet,
                lat,
                lon,
                timestamp_start::text AS timestamp,
                confidence_raw AS confidence,
                NULL AS alert_tier,
                source_type
            FROM observations
            WHERE source_name ILIKE :q
               OR source_type ILIKE :q
               OR CAST(signal_summary AS text) ILIKE :q
            ORDER BY timestamp_start DESC
            LIMIT :lim
        """)
        rows = await db.execute(obs_sql, params)
        for row in rows.mappings():
            results.append(SearchResult(**row))

    # Search historical events
    if "historical" in search_types:
        hist_sql = text("""
            SELECT
                'historical' AS type,
                reference_event_id::text AS id,
                event_label AS title,
                COALESCE(event_class, '') AS snippet,
                NULL::float AS lat,
                NULL::float AS lon,
                datetime_::text AS timestamp,
                NULL::float AS confidence,
                NULL AS alert_tier,
                source_provenance AS source_type
            FROM historical_reference_events
            WHERE event_label ILIKE :q
               OR event_class ILIKE :q
               OR weapon_class ILIKE :q
               OR target_class ILIKE :q
               OR source_provenance ILIKE :q
            ORDER BY datetime_ DESC
            LIMIT :lim
        """)
        rows = await db.execute(hist_sql, params)
        for row in rows.mappings():
            results.append(SearchResult(**row))

    # Sort by timestamp descending (newest first), limit total
    results.sort(key=lambda r: r.timestamp or "", reverse=True)
    return results[:limit]

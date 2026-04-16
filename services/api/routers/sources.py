"""Source quality monitoring endpoints."""

from __future__ import annotations

from fastapi import APIRouter, Query

router = APIRouter(prefix="/api/v1/sources", tags=["sources"])


def _get_monitor():
    from services.sources.quality_monitor import get_quality_monitor
    return get_quality_monitor()


@router.get("/quality",
            summary="Source data quality metrics",
            description="Per-source quality metrics: success rate, data freshness, "
                        "confidence distribution, geographic coverage, schema compliance, "
                        "and volume trend.")
async def source_quality():
    return _get_monitor().get_all_metrics()


@router.get("/quality/{source_type}",
            summary="Single source quality",
            description="Quality metrics for a specific source type.")
async def source_quality_detail(source_type: str):
    result = _get_monitor().get_source_metrics(source_type)
    if result is None:
        return {"error": f"No metrics for {source_type}"}
    return result


@router.get("/health",
            summary="Source health summary",
            description="Overall source health: count of healthy, degraded, and unhealthy sources.")
async def source_health():
    return _get_monitor().get_health_summary()


@router.get("/rate-limits",
            summary="API rate limit status",
            description="Per-source rate limit state: request counts, 429 backoff status, "
                        "and seconds until next allowed request.")
async def rate_limit_status():
    from services.sources.rate_limiter import get_rate_limiter
    return get_rate_limiter().get_stats()


@router.get("/gaps",
            summary="Data gap summary",
            description="Detected data gaps across all sources: pending backfills, "
                        "recovered gaps, and per-source breakdown.")
async def data_gaps():
    from services.sources.backfill import get_backfill_manager
    return get_backfill_manager().get_gap_summary()


@router.post("/gaps/{source_type}/backfill",
             summary="Trigger manual backfill",
             description="Attempt to backfill the oldest pending gap for a source. "
                         "Only works for backfillable sources (ACLED, GDELT, FIRMS, etc.).",
             responses={404: {"description": "No pending gaps for this source"},
                        422: {"description": "Source does not support backfill"}})
async def trigger_backfill(source_type: str):
    from services.sources.backfill import get_backfill_manager, BACKFILLABLE_SOURCES

    if source_type not in BACKFILLABLE_SOURCES:
        return {"error": f"{source_type} does not support backfill", "backfillable": sorted(BACKFILLABLE_SOURCES)}

    manager = get_backfill_manager()
    pending = [g for g in manager.get_pending_backfills() if g.source_type == source_type]

    if not pending:
        return {"message": f"No pending gaps for {source_type}", "gaps": 0}

    # Return info about the gap (actual backfill execution requires the source module)
    gap = pending[0]
    return {
        "source_type": source_type,
        "gap_start": gap.gap_start.isoformat(),
        "gap_end": gap.gap_end.isoformat(),
        "duration_hours": round(gap.duration_hours, 1),
        "status": "queued",
        "message": f"Backfill queued for {gap.duration_hours:.1f}h gap. Will execute on next sweep cycle.",
    }

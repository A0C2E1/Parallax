"""Correlation analysis endpoints — clusters, graph stats, on-demand analysis."""

from __future__ import annotations

import logging

from fastapi import APIRouter, BackgroundTasks, Depends, Query
from pydantic import BaseModel
from sqlalchemy.ext.asyncio import AsyncSession

from services.api.auth import Role, get_current_user, require_role
from services.api.deps import get_db

logger = logging.getLogger(__name__)
router = APIRouter(prefix="/api/v1/correlation", tags=["correlation"])

# In-memory cache of latest results (updated after each correlation run)
_latest_result: dict | None = None


class ClusterSummary(BaseModel):
    cluster_id: int
    center_lat: float
    center_lon: float
    source_types: list[str]
    domains: list[str]
    observation_count: int
    quality: float
    spatial_radius_km: float
    bayesian_posterior: float | None = None


class GraphStats(BaseModel):
    node_count: int = 0
    edge_count: int = 0
    component_count: int = 0
    largest_component_size: int = 0


class GroupSummary(BaseModel):
    group_id: int
    observation_count: int
    domains: list[str]
    source_types: list[str]
    spatial_extent_km: float
    time_span_hours: float
    link_count: int


class AnalyzeResponse(BaseModel):
    status: str
    message: str


# ---- Endpoints ----


@router.get("/clusters", response_model=list[ClusterSummary],
            summary="List spatiotemporal clusters",
            description="HDBSCAN-generated clusters from the most recent correlation run. "
                        "Each cluster includes Bayesian posterior confidence and multi-domain source breakdown.")
async def list_clusters(
    _user: dict = Depends(get_current_user),
    min_quality: float = Query(0.3, ge=0.0, le=1.0, description="Minimum cluster quality score (0-1)"),
    limit: int = Query(50, ge=1, le=500, description="Maximum clusters to return"),
):
    if _latest_result is None:
        return []

    clusters = _latest_result.get("clusters", [])
    results = []

    for item in clusters[:limit]:
        if isinstance(item, tuple) and len(item) == 2:
            cluster, fusion = item
        else:
            continue

        if cluster.cluster_quality < min_quality:
            continue

        results.append(
            ClusterSummary(
                cluster_id=cluster.cluster_id,
                center_lat=cluster.center_lat,
                center_lon=cluster.center_lon,
                source_types=sorted(cluster.source_types),
                domains=sorted(cluster.domains),
                observation_count=len(cluster.observations),
                quality=cluster.cluster_quality,
                spatial_radius_km=cluster.spatial_radius_km,
                bayesian_posterior=fusion.posterior_confidence,
            )
        )

    return results


@router.get("/graph/stats", response_model=GraphStats,
            summary="Graph analysis statistics",
            description="Node/edge/component counts from the cross-domain graph linking analysis.")
async def graph_stats():
    if _latest_result is None:
        return GraphStats()

    stats = _latest_result.get("stats", {})
    return GraphStats(
        node_count=stats.get("graph_nodes", 0),
        edge_count=stats.get("graph_edges", 0),
        component_count=stats.get("linked_groups", 0),
        largest_component_size=0,
    )


@router.get("/graph/groups", response_model=list[GroupSummary],
            summary="List linked event groups",
            description="Cross-domain event groups identified by graph connectivity analysis. "
                        "Each group spans multiple source types linked by spatial, temporal, or entity edges.")
async def list_groups(limit: int = Query(20, ge=1, le=100, description="Maximum groups to return")):
    if _latest_result is None:
        return []

    groups = _latest_result.get("graph_groups", [])
    return [
        GroupSummary(
            group_id=g.group_id,
            observation_count=len(g.observations),
            domains=sorted(g.domains),
            source_types=sorted(g.source_types),
            spatial_extent_km=g.spatial_extent_km,
            time_span_hours=round(g.time_span.total_seconds() / 3600, 2),
            link_count=len(g.links),
        )
        for g in groups[:limit]
    ]


@router.post("/analyze", response_model=AnalyzeResponse, status_code=202,
             summary="Trigger correlation analysis",
             description="Run HDBSCAN + Bayesian + graph correlation on demand. Executes in background. "
                         "Results available via /clusters and /graph endpoints after completion.")
async def trigger_analysis(
    _user: dict = Depends(require_role(Role.OPERATOR)),
    time_window_hours: float = Query(48.0, ge=1.0, le=168.0, description="Observation lookback window in hours"),
    background_tasks: BackgroundTasks = BackgroundTasks(),
    db: AsyncSession = Depends(get_db),
):
    background_tasks.add_task(_run_analysis, time_window_hours)
    return AnalyzeResponse(
        status="running",
        message=f"Correlation analysis started (window={time_window_hours}h)",
    )


async def _run_analysis(time_window_hours: float) -> None:
    global _latest_result
    try:
        from services.correlation.pipeline import CorrelationPipeline
        from services.db.engine import async_session_factory

        pipeline = CorrelationPipeline()
        async with async_session_factory() as session:
            _latest_result = await pipeline.evaluate(
                session, time_window_hours=time_window_hours
            )
    except Exception as exc:
        logger.error("Background correlation failed: %s", exc, exc_info=True)


def update_latest_result(result: dict) -> None:
    """Called by the sweep runner to cache the latest correlation result."""
    global _latest_result
    _latest_result = result


# ---- Chain detection endpoints ----


@router.get("/chains", summary="Discovered event chains",
            description="Temporal event chains from the latest correlation run. "
                        "Each chain is a sequence of events across domains with timing constraints.")
async def list_chains(
    min_confidence: float = Query(0.3, ge=0.0, le=1.0, description="Minimum chain confidence"),
    template_id: str | None = Query(None, description="Filter by template ID"),
    limit: int = Query(50, ge=1, le=200, description="Maximum chains"),
):
    if _latest_result is None:
        return []

    chains = _latest_result.get("chains", [])
    results = []

    for chain in chains:
        if chain.confidence < min_confidence:
            continue
        if template_id and chain.template_id != template_id:
            continue

        results.append({
            "chain_id": chain.chain_id,
            "template_id": chain.template_id,
            "template_name": chain.template_name,
            "confidence": chain.confidence,
            "spatial_coherence": chain.spatial_coherence,
            "temporal_precision": chain.temporal_precision,
            "duration_hours": chain.total_duration_hours,
            "link_count": len(chain.links),
            "domains": sorted(set(l.source_domain for l in chain.links)),
            "center_lat": chain.center_lat,
            "center_lon": chain.center_lon,
        })

    return results[:limit]


@router.get("/chains/{chain_id}", summary="Chain detail",
            description="Full event chain with link-by-link detail.",
            responses={404: {"description": "Chain not found"}})
async def get_chain(chain_id: str):
    if _latest_result is None:
        from fastapi import HTTPException
        raise HTTPException(404, "No correlation data available")

    chains = _latest_result.get("chains", [])
    for chain in chains:
        if chain.chain_id == chain_id:
            return {
                "chain_id": chain.chain_id,
                "template_id": chain.template_id,
                "template_name": chain.template_name,
                "confidence": chain.confidence,
                "spatial_coherence": chain.spatial_coherence,
                "temporal_precision": chain.temporal_precision,
                "duration_hours": chain.total_duration_hours,
                "center_lat": chain.center_lat,
                "center_lon": chain.center_lon,
                "links": [
                    {
                        "domain": l.source_domain,
                        "event_type": l.event_type,
                        "timestamp": l.timestamp.isoformat(),
                        "lat": l.lat,
                        "lon": l.lon,
                        "confidence": l.confidence,
                    }
                    for l in chain.links
                ],
            }

    from fastapi import HTTPException
    raise HTTPException(404, f"Chain '{chain_id}' not found")


# ---- Recurrence endpoints ----


@router.get("/recurrence", summary="Recurring event patterns",
            description="Detected periodic patterns from autocorrelation analysis.")
async def list_recurrence():
    if _latest_result is None:
        return []

    patterns = _latest_result.get("recurring_patterns", [])
    return [
        {
            "pattern_id": p.pattern_id,
            "region": p.region,
            "center_lat": p.center_lat,
            "center_lon": p.center_lon,
            "period_hours": p.period_hours,
            "confidence": p.confidence,
            "autocorrelation": p.autocorrelation,
            "event_count": p.event_count,
            "source_types": sorted(p.source_types),
            "description": p.description,
        }
        for p in patterns
    ]


# ---- Escalation endpoints ----


@router.get("/escalation", summary="Regional escalation status",
            description="Activity trend analysis per geographic region. "
                        "Escalation score ranges from -1 (de-escalating) to +1 (escalating).")
async def list_escalation(
    status_filter: str | None = Query(None, description="Filter: escalating, de_escalating, new_hotspot, cooling, stable"),
):
    if _latest_result is None:
        return []

    regions = _latest_result.get("escalation", [])
    results = []

    for r in regions:
        if status_filter and r.status != status_filter:
            continue
        results.append({
            "region_key": r.region_key,
            "center_lat": r.center_lat,
            "center_lon": r.center_lon,
            "status": r.status,
            "escalation_score": r.escalation_score,
            "rate_change_pct": r.rate_change_pct,
            "severity_change": r.severity_change,
            "domain_expansion": r.domain_expansion,
            "current_event_count": r.current_event_count,
            "current_domain_count": r.current_domain_count,
            "baseline_event_rate": round(r.baseline_event_rate, 2),
        })

    return results


@router.get("/escalation/map", summary="Escalation GeoJSON",
            description="Regional escalation as GeoJSON for map visualization. "
                        "Each feature is a region point colored by escalation score.")
async def escalation_geojson():
    from fastapi.responses import JSONResponse

    if _latest_result is None:
        return JSONResponse(
            content={"type": "FeatureCollection", "features": []},
            headers={"Content-Type": "application/geo+json"},
        )

    regions = _latest_result.get("escalation", [])
    features = []

    for r in regions:
        if r.current_event_count == 0 and r.status == "stable":
            continue

        features.append({
            "type": "Feature",
            "geometry": {
                "type": "Point",
                "coordinates": [r.center_lon, r.center_lat],
            },
            "properties": {
                "region_key": r.region_key,
                "status": r.status,
                "escalation_score": r.escalation_score,
                "rate_change_pct": r.rate_change_pct,
                "event_count": r.current_event_count,
                "domain_count": r.current_domain_count,
                "marker_color": _escalation_color(r.status, r.escalation_score),
            },
        })

    geojson = {"type": "FeatureCollection", "features": features}
    return JSONResponse(
        content=geojson,
        headers={"Content-Type": "application/geo+json",
                 "X-Feature-Count": str(len(features))},
    )


def _escalation_color(status: str, score: float) -> str:
    if status == "new_hotspot":
        return "#ef4444"
    if status == "escalating":
        return "#ef4444" if score > 0.7 else "#f59e0b"
    if status == "de_escalating":
        return "#22c55e"
    if status == "cooling":
        return "#3b82f6"
    return "#64748b"

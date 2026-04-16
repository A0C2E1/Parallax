"""Unified correlation pipeline.

Runs after each sweep cycle and orchestrates 8 analysis stages:

1. Fetch recent observations from all sources
2. HDBSCAN spatiotemporal clustering
3. Bayesian confidence fusion per cluster
4. Graph-based event linking
5. Temporal event chain detection
6. Pattern matching on clusters
7. Recurrence detection (periodic — every 10 evaluations)
8. Regional escalation tracking

All results are deduplicated and persisted as Candidate Events.
"""

from __future__ import annotations

import logging
from datetime import datetime, timedelta, timezone

from sqlalchemy.ext.asyncio import AsyncSession

from services.correlation.bayesian_fusion import BayesianFusionEngine
from services.correlation.chains import ChainDetector
from services.correlation.clustering import SpatiotemporalClusterer
from services.correlation.escalation import EscalationTracker
from services.correlation.event_graph import EventGraphBuilder
from services.correlation.patterns import PatternLibrary
from services.correlation.recurrence import RecurrenceDetector
from services.db.repository import get_observations, insert_candidate_event
from services.shared.geo_utils import haversine
from services.shared.schemas import AlertTier, CandidateEventCreate, ObservationRead

logger = logging.getLogger("correlation_pipeline")


class CorrelationPipeline:
    """Orchestrate all correlation analyses into unified events."""

    MODEL_VERSION = "correlation-v0.2"

    def __init__(self, config: dict | None = None) -> None:
        cfg = config or {}

        # Stage 2: HDBSCAN clustering
        self.clusterer = SpatiotemporalClusterer(
            min_cluster_size=cfg.get("min_cluster_size", 3),
            min_samples=cfg.get("min_samples", 2),
            time_scale_hours=cfg.get("time_scale_hours", 24.0),
            spatial_scale_km=cfg.get("spatial_scale_km", 100.0),
        )

        # Stage 3: Bayesian fusion
        self.fusion = BayesianFusionEngine(
            base_prior=cfg.get("base_prior", 0.10),
        )

        # Stage 4: Graph linking
        self.graph_builder = EventGraphBuilder(
            spatial_threshold_km=cfg.get("graph_spatial_km", 50.0),
            temporal_threshold_hours=cfg.get("graph_temporal_hours", 24.0),
        )

        # Stage 5: Temporal chain detection
        self.chain_detector = ChainDetector()

        # Stage 6: Pattern matching
        self.pattern_library = PatternLibrary()

        # Stage 7: Recurrence detection
        self.recurrence_detector = RecurrenceDetector(
            grid_size_deg=cfg.get("recurrence_grid_deg", 1.0),
        )

        # Stage 8: Escalation tracking
        self.escalation_tracker = EscalationTracker(
            grid_size_deg=cfg.get("escalation_grid_deg", 2.0),
            current_window_hours=cfg.get("escalation_current_hours", 48),
            baseline_window_hours=cfg.get("escalation_baseline_hours", 336),
        )

        # Internal counters
        self._recurrence_counter = 0

    # ------------------------------------------------------------------
    # Main entry point
    # ------------------------------------------------------------------

    async def evaluate(
        self,
        session: AsyncSession,
        time_window_hours: float = 48.0,
    ) -> dict:
        """Full correlation analysis on recent observations.

        Returns ``{"clusters", "graph_groups", "chains", "events_created", "stats"}``.
        """
        logger.info(
            "--- Correlation analysis (window=%.0fh) ---", time_window_hours,
        )
        t0 = datetime.now(timezone.utc)

        # 1. Fetch observations
        since = datetime.now(timezone.utc) - timedelta(hours=time_window_hours)
        orm_rows = await get_observations(session, time_start=since, limit=20_000)
        obs = _orm_to_schemas(orm_rows)
        logger.info("  %d observations loaded", len(obs))

        if len(obs) < 5:
            return _empty_result(len(obs))

        # 2. HDBSCAN clustering
        clusters = self.clusterer.cluster(obs)
        logger.info("  HDBSCAN: %d clusters", len(clusters))

        # 3. Bayesian fusion per cluster
        fused = [(c, self.fusion.fuse_cluster(c)) for c in clusters]

        # 4. Graph linking
        graph = self.graph_builder.build_graph(obs)
        groups = self.graph_builder.find_linked_groups(graph, min_group_size=2)
        logger.info(
            "  Graph: %d nodes, %d edges, %d groups",
            graph.number_of_nodes(), graph.number_of_edges(), len(groups),
        )

        # Generate events from stages 2-4
        cluster_events = self._cluster_events(fused)
        graph_events = self.graph_builder.groups_to_events(
            groups, min_domains=2, model_version=self.MODEL_VERSION,
        )

        # 5. Temporal chain detection
        chains = self.chain_detector.detect_chains(obs)
        chain_events = self.chain_detector.chains_to_events(chains, model_version=self.MODEL_VERSION)
        logger.info("  Chains: %d detected, %d events", len(chains), len(chain_events))

        # 6. Pattern matching on clusters
        patterns_matched = 0
        for cluster, fusion_result in fused:
            try:
                matches = self.pattern_library.score_event(
                    event_domains=cluster.domains,
                    event_observations=cluster.observations,
                    spatial_radius_km=cluster.spatial_radius_km,
                    duration_hours=(cluster.time_end - cluster.time_start).total_seconds() / 3600
                    if cluster.time_end and cluster.time_start else 1.0,
                )
                if matches:
                    best = matches[0]
                    self.pattern_library.record_match(best["pattern_id"], best["score"])
                    patterns_matched += 1
                    # Attach pattern label to the cluster event
                    for ev in cluster_events:
                        if ev.lat == cluster.center_lat and ev.lon == cluster.center_lon:
                            if ev.explanation_detail is None:
                                ev.explanation_detail = {}
                            ev.explanation_detail["matched_pattern"] = best
                            break
            except Exception:
                pass
        logger.info("  Patterns: %d clusters matched", patterns_matched)

        # 7. Recurrence detection (every 10th evaluation)
        self._recurrence_counter += 1
        recurring_patterns = []
        if self._recurrence_counter >= 10:
            self._recurrence_counter = 0
            try:
                recurring_patterns = self.recurrence_detector.detect(obs, time_window_days=30)
                logger.info("  Recurrence: %d periodic patterns", len(recurring_patterns))
            except Exception as exc:
                logger.debug("Recurrence detection failed: %s", exc)

        # 8. Escalation tracking
        escalation_results = self.escalation_tracker.analyze(obs)
        escalating = [r for r in escalation_results if r.status in ("escalating", "new_hotspot")]
        logger.info("  Escalation: %d regions escalating/new", len(escalating))

        escalation_events = self._escalation_events(escalating)

        # Combine all event sources and deduplicate
        all_events = _deduplicate(
            cluster_events + graph_events + chain_events + escalation_events,
        )

        # Persist
        event_ids = []
        for ev in all_events:
            try:
                event_ids.append(await insert_candidate_event(session, ev))
            except Exception as exc:
                logger.error("Persist failed: %s", exc)

        elapsed = (datetime.now(timezone.utc) - t0).total_seconds()

        stats = {
            "observations": len(obs),
            "clusters_found": len(clusters),
            "graph_nodes": graph.number_of_nodes(),
            "graph_edges": graph.number_of_edges(),
            "linked_groups": len(groups),
            "chains_detected": len(chains),
            "patterns_matched": patterns_matched,
            "recurring_patterns": len(recurring_patterns),
            "escalating_regions": len(escalating),
            "events_created": len(event_ids),
            "duration_seconds": round(elapsed, 2),
            "by_tier": {
                "flash": sum(1 for e in all_events if e.alert_tier == AlertTier.FLASH),
                "priority": sum(1 for e in all_events if e.alert_tier == AlertTier.PRIORITY),
                "routine": sum(1 for e in all_events if e.alert_tier == AlertTier.ROUTINE),
            },
        }

        logger.info("  Done: %d events in %.2fs", stats["events_created"], elapsed)
        return {
            "clusters": fused,
            "graph_groups": groups,
            "chains": chains,
            "recurring_patterns": recurring_patterns,
            "escalation": escalation_results,
            "events_created": event_ids,
            "stats": stats,
        }

    # ------------------------------------------------------------------
    # Cluster → Event
    # ------------------------------------------------------------------

    def _cluster_events(self, fused) -> list[CandidateEventCreate]:
        events: list[CandidateEventCreate] = []

        for cluster, fusion in fused:
            if fusion.posterior_confidence < 0.30:
                continue

            tier = _score_to_tier(fusion.posterior_confidence, len(cluster.domains))

            obs_ids = [
                o.observation_id
                for o in cluster.observations
                if hasattr(o, "observation_id") and o.observation_id
            ]

            events.append(
                CandidateEventCreate(
                    event_type_candidate="correlated_cluster",
                    alert_tier=tier,
                    time_window_start=cluster.time_start,
                    time_window_end=cluster.time_end,
                    lat=cluster.center_lat,
                    lon=cluster.center_lon,
                    location_radius_m=cluster.spatial_radius_km * 1000,
                    source_count=len(cluster.observations),
                    domain_count=len(cluster.domains),
                    supporting_observations=obs_ids or None,
                    confidence_score=fusion.posterior_confidence,
                    model_version=self.MODEL_VERSION,
                    explanation_summary=fusion.explanation,
                    explanation_detail={
                        "analysis": "hdbscan_bayesian_fusion",
                        "cluster_quality": cluster.cluster_quality,
                        "bayesian_posterior": fusion.posterior_confidence,
                        "bayesian_prior": fusion.prior,
                        "evidence_count": fusion.evidence_count,
                        "domains": sorted(cluster.domains),
                        "source_types": sorted(cluster.source_types),
                        "update_history": fusion.update_history,
                    },
                )
            )

        return events

    # ------------------------------------------------------------------
    # Escalation → Event
    # ------------------------------------------------------------------

    def _escalation_events(self, escalating: list) -> list[CandidateEventCreate]:
        events = []

        for region in escalating:
            tier = (
                AlertTier.FLASH
                if region.status == "escalating" and region.escalation_score > 0.7
                else AlertTier.PRIORITY
            )

            events.append(
                CandidateEventCreate(
                    event_type_candidate=f"regional_{region.status}",
                    alert_tier=tier,
                    time_window_start=region.window_start or (datetime.now(timezone.utc) - timedelta(hours=48)),
                    time_window_end=region.window_end or datetime.now(timezone.utc),
                    lat=region.center_lat,
                    lon=region.center_lon,
                    location_radius_m=self.escalation_tracker.grid_size * 111 * 1000,
                    source_count=region.current_event_count,
                    domain_count=region.current_domain_count,
                    confidence_score=min(abs(region.escalation_score), 0.95),
                    model_version=self.MODEL_VERSION,
                    explanation_summary=(
                        f"Regional {region.status}: activity rate changed "
                        f"{region.rate_change_pct:+.0f}% in region ({region.region_key}), "
                        f"{region.current_event_count} events from "
                        f"{region.current_domain_count} domain(s)"
                    ),
                    explanation_detail={
                        "analysis": "escalation_tracking",
                        "region": region.region_key,
                        "status": region.status,
                        "escalation_score": region.escalation_score,
                        "rate_change_pct": region.rate_change_pct,
                        "severity_change": region.severity_change,
                        "domain_expansion": region.domain_expansion,
                        "current_events": region.current_event_count,
                        "baseline_rate_per_day": region.baseline_event_rate,
                    },
                )
            )

        return events


# ======================================================================
# Helpers
# ======================================================================


def _score_to_tier(confidence: float, domain_count: int) -> AlertTier:
    if confidence > 0.7 and domain_count >= 3:
        return AlertTier.FLASH
    if confidence > 0.5 and domain_count >= 2:
        return AlertTier.PRIORITY
    return AlertTier.ROUTINE


def _deduplicate(
    events: list[CandidateEventCreate],
    radius_km: float = 30.0,
    time_hours: float = 6.0,
) -> list[CandidateEventCreate]:
    """Remove near-duplicate events (keep highest confidence)."""
    if len(events) <= 1:
        return events

    events.sort(key=lambda e: e.confidence_score, reverse=True)
    kept: list[CandidateEventCreate] = []

    for ev in events:
        dup = False
        if ev.lat is not None:
            for ex in kept:
                if ex.lat is None:
                    continue
                d = haversine(ev.lat, ev.lon, ex.lat, ex.lon)
                dt = abs(
                    (ev.time_window_start - ex.time_window_start).total_seconds()
                ) / 3600
                if d < radius_km and dt < time_hours:
                    dup = True
                    break
        if not dup:
            kept.append(ev)

    return kept


def _orm_to_schemas(rows: list) -> list[ObservationRead]:
    result: list[ObservationRead] = []
    for obj in rows:
        try:
            result.append(
                ObservationRead(
                    observation_id=obj.observation_id,
                    source_type=obj.source_type,
                    source_name=obj.source_name,
                    timestamp_start=obj.timestamp_start,
                    timestamp_end=obj.timestamp_end,
                    lat=obj.lat,
                    lon=obj.lon,
                    altitude_m=obj.altitude_m,
                    raw_payload_ref=obj.raw_payload_ref,
                    signal_summary=obj.signal_summary,
                    confidence_raw=obj.confidence_raw,
                    metadata=obj.metadata_,
                    sweep_id=obj.sweep_id,
                    ingested_at=obj.ingested_at,
                )
            )
        except Exception:
            pass
    return result


def _empty_result(n_obs: int) -> dict:
    return {
        "clusters": [],
        "graph_groups": [],
        "chains": [],
        "recurring_patterns": [],
        "escalation": [],
        "events_created": [],
        "stats": {"observations": n_obs, "events_created": 0},
    }

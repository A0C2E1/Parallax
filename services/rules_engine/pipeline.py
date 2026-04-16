"""Rules pipeline — integrates the rules engine with the sweep cycle.

After each sweep completes, the pipeline:

1. Retrieves observations from the current (and previous) sweep.
2. Computes the sweep delta.
3. Builds a :class:`RuleContext` and evaluates all registered rules.
4. Deduplicates matches against recently created events.
5. Converts matches to :class:`CandidateEventCreate` records and persists them.
6. Returns structured results for the dashboard alert feed.

Usage (called from the sweep runner or a background task)::

    pipeline = RulesPipeline()
    result   = await pipeline.evaluate_sweep(session, sweep_id)
    # result["stats"], result["events_created"], result["delta"]
"""

from __future__ import annotations

import logging
from datetime import datetime, timedelta, timezone
from uuid import UUID

from sqlalchemy import select, func
from sqlalchemy.ext.asyncio import AsyncSession

from services.db.models import CandidateEvent
from services.db.repository import (
    get_observations,
    insert_candidate_event,
)
from services.rules_engine.delta import SweepDelta, SweepDeltaEngine
from services.rules_engine.engine import RuleContext, RuleMatch, RulesEngine
from services.rules_engine.rules.agreement import SourceAgreementRule
from services.rules_engine.rules.cross_domain import (
    ConflictFlightAnomaly,
    ConflictThermalCorrelation,
    TripleDomainCorrelation,
)
from services.rules_engine.rules.proximity import (
    SpatialProximityRule,
    TimingOverlapRule,
)
from services.rules_engine.rules.thresholds import (
    ConflictFatalityRule,
    FRPExtremeRule,
    HighConfidenceCluster,
    ObservationRateSpike,
)
from services.shared.geo_utils import haversine
from services.shared.schemas import CandidateEventCreate, ObservationRead

logger = logging.getLogger("rules_pipeline")

# Deduplication: don't create a new event within this radius + time of an
# existing one of the same type.
_DEDUP_RADIUS_KM = 30.0
_DEDUP_HOURS = 2.0


class RulesPipeline:
    """Orchestrates rule evaluation after each sweep cycle."""

    MODEL_VERSION = "rules-v0.1"

    def __init__(self, config: dict | None = None) -> None:
        self.config = config or {}

        # Rules engine
        self.engine = RulesEngine()
        self._register_default_rules()

        # Delta engine
        self.delta_engine = SweepDeltaEngine(
            grid_size_deg=self.config.get("delta_grid_size_deg", 2.0),
        )

        # Cached state for inter-sweep delta
        self._previous_observations: list[ObservationRead] = []
        self._previous_sweep_id: str | None = None

    # ------------------------------------------------------------------
    # Rule registration
    # ------------------------------------------------------------------

    def _register_default_rules(self) -> None:
        """Register the full rule set with configurable thresholds."""
        cfg = self.config

        rules = [
            # ---- Cross-domain (highest priority) ----
            TripleDomainCorrelation(
                radius_km=cfg.get("triple_radius_km", 75.0),
                time_window_hours=cfg.get("triple_time_hours", 12.0),
            ),
            ConflictThermalCorrelation(
                radius_km=cfg.get("conflict_thermal_radius_km", 30.0),
                time_window_hours=cfg.get("conflict_thermal_time_hours", 6.0),
            ),
            ConflictFlightAnomaly(
                radius_km=cfg.get("conflict_flight_radius_km", 100.0),
                time_window_hours=cfg.get("conflict_flight_time_hours", 12.0),
            ),
            # ---- Thresholds ----
            FRPExtremeRule(
                frp_threshold_mw=cfg.get("frp_threshold_mw", 500.0),
                flash_threshold_mw=cfg.get("frp_flash_threshold_mw", 1000.0),
            ),
            ConflictFatalityRule(
                fatality_threshold=cfg.get("fatality_threshold", 10),
                flash_threshold=cfg.get("fatality_flash_threshold", 50),
            ),
            HighConfidenceCluster(
                confidence_threshold=cfg.get("cluster_confidence_threshold", 0.8),
                min_cluster_size=cfg.get("cluster_min_size", 5),
            ),
            ObservationRateSpike(
                spike_multiplier=cfg.get("rate_spike_multiplier", 3.0),
                min_count=cfg.get("rate_spike_min_count", 10),
            ),
            # ---- Agreement ----
            SourceAgreementRule(
                radius_km=cfg.get("agreement_radius_km", 50.0),
                time_window_hours=cfg.get("agreement_time_hours", 24.0),
                min_sources=cfg.get("agreement_min_sources", 3),
            ),
            # ---- Proximity & timing ----
            SpatialProximityRule(
                radius_km=cfg.get("proximity_radius_km", 50.0),
                min_sources=cfg.get("proximity_min_sources", 2),
            ),
            TimingOverlapRule(
                window_seconds=cfg.get("timing_window_seconds", 300),
                min_sources=cfg.get("timing_min_sources", 3),
            ),
        ]

        self.engine.register_all(rules)
        logger.info("Registered %d rules", len(rules))

    # ------------------------------------------------------------------
    # Main entry point
    # ------------------------------------------------------------------

    async def evaluate_sweep(
        self,
        session: AsyncSession,
        sweep_id: str,
    ) -> dict:
        """Run the full rules pipeline for a completed sweep.

        Returns a dict with keys ``matches``, ``events_created``,
        ``delta``, and ``stats``.
        """
        logger.info("--- Rules evaluation for sweep %s ---", sweep_id)
        t0 = datetime.now(timezone.utc)

        # 1. Fetch current sweep observations
        current_orm = await get_observations(
            session, sweep_id=sweep_id, limit=10_000
        )
        current_obs = _orm_list_to_schemas(current_orm)
        logger.info("Current sweep: %d observations", len(current_obs))

        # 2. Compute delta
        delta = self.delta_engine.compute_delta(
            current_observations=current_obs,
            previous_observations=self._previous_observations,
            current_sweep_id=sweep_id,
            previous_sweep_id=self._previous_sweep_id,
        )

        # 3. Build context
        context = RuleContext(
            current_observations=current_obs,
            previous_observations=self._previous_observations,
            sweep_id=sweep_id,
        )

        # 4. Evaluate rules
        matches = self.engine.evaluate(context)

        # 5. Deduplicate against recent existing events
        matches = await self._deduplicate_against_existing(session, matches)

        # 6. Convert to candidate events and persist
        candidate_events = self.engine.matches_to_candidate_events(
            matches, self.MODEL_VERSION
        )

        event_ids: list[UUID] = []
        for event in candidate_events:
            try:
                eid = await insert_candidate_event(session, event)
                event_ids.append(eid)
            except Exception as exc:
                logger.error("Failed to persist candidate event: %s", exc)

        # 7. Cache for next sweep
        self._previous_observations = current_obs
        self._previous_sweep_id = sweep_id

        elapsed = (datetime.now(timezone.utc) - t0).total_seconds()

        flash = sum(1 for m in matches if m.severity.value == "flash")
        priority = sum(1 for m in matches if m.severity.value == "priority")
        routine = sum(1 for m in matches if m.severity.value == "routine")

        stats = {
            "sweep_id": sweep_id,
            "observations_evaluated": len(current_obs),
            "rules_evaluated": len(self.engine.rules),
            "matches_found": len(matches),
            "events_created": len(event_ids),
            "delta_records": len(delta.records),
            "duration_seconds": round(elapsed, 2),
            "matches_by_tier": {
                "flash": flash,
                "priority": priority,
                "routine": routine,
            },
        }

        logger.info(
            "Rules evaluation complete: %d matches → %d events "
            "(FLASH:%d PRIORITY:%d ROUTINE:%d) in %.2fs",
            stats["matches_found"],
            stats["events_created"],
            flash,
            priority,
            routine,
            elapsed,
        )

        # Persist stats and delta to Redis for the /rules API
        await self._cache_to_redis(stats, delta)

        return {
            "matches": matches,
            "events_created": event_ids,
            "delta": delta,
            "stats": stats,
        }

    # ------------------------------------------------------------------
    # Deduplication
    # ------------------------------------------------------------------

    async def _cache_to_redis(self, stats: dict, delta: SweepDelta) -> None:
        """Persist latest stats and delta to Redis for the /rules API."""
        try:
            import json as _json

            from services.api.deps import get_redis

            r = await get_redis()
            await r.set(
                "rules:latest_stats",
                _json.dumps(stats, default=str),
                ex=3600,
            )

            delta_dict = {
                "current_sweep_id": delta.current_sweep_id,
                "previous_sweep_id": delta.previous_sweep_id,
                "new_observations": delta.new_observations,
                "disappeared_observations": delta.disappeared_observations,
                "source_deltas": delta.source_deltas,
                "region_deltas": {
                    k: {kk: vv for kk, vv in v.items() if kk != "obs"}
                    for k, v in delta.region_deltas.items()
                },
                "records": [
                    {
                        "delta_type": rec.delta_type,
                        "source_type": rec.source_type,
                        "description": rec.description,
                        "severity": rec.severity,
                        "region": rec.region,
                        "lat": rec.lat,
                        "lon": rec.lon,
                    }
                    for rec in delta.records
                ],
            }
            await r.set(
                "rules:latest_delta",
                _json.dumps(delta_dict, default=str),
                ex=3600,
            )
        except Exception as exc:
            logger.debug("Failed to cache rules results to Redis: %s", exc)

    async def _deduplicate_against_existing(
        self,
        session: AsyncSession,
        matches: list[RuleMatch],
    ) -> list[RuleMatch]:
        """Remove matches that duplicate recently created events.

        A match is considered a duplicate if a CandidateEvent with the same
        ``event_type_candidate`` was created within the last
        ``_DEDUP_HOURS`` hours and within ``_DEDUP_RADIUS_KM`` km of the
        match centroid.
        """
        if not matches:
            return []

        cutoff = datetime.now(timezone.utc) - timedelta(hours=_DEDUP_HOURS)

        # Fetch recent events once
        result = await session.execute(
            select(CandidateEvent).where(CandidateEvent.created_at >= cutoff)
        )
        recent_events = list(result.scalars().all())

        if not recent_events:
            return matches

        kept: list[RuleMatch] = []

        for match in matches:
            if match.center_lat is None or match.center_lon is None:
                kept.append(match)
                continue

            is_dup = False
            for evt in recent_events:
                if evt.event_type_candidate != match.event_type:
                    continue

                # Extract event location (simplified — use supporting_observations centroid)
                # For now, check if any recent event of same type is nearby
                # This requires location_estimate; skip if unavailable
                try:
                    from geoalchemy2.shape import to_shape

                    if evt.location_estimate is not None:
                        pt = to_shape(evt.location_estimate)
                        dist = haversine(
                            match.center_lat,
                            match.center_lon,
                            pt.y,
                            pt.x,
                        )
                        if dist < _DEDUP_RADIUS_KM:
                            is_dup = True
                            break
                except Exception:
                    pass

            if not is_dup:
                kept.append(match)
            else:
                logger.debug(
                    "Deduplicated match %s near (%.2f, %.2f)",
                    match.rule_id,
                    match.center_lat,
                    match.center_lon,
                )

        logger.info(
            "Deduplication: %d matches → %d after removing %d duplicates",
            len(matches),
            len(kept),
            len(matches) - len(kept),
        )
        return kept

    # ------------------------------------------------------------------
    # Introspection
    # ------------------------------------------------------------------

    def get_rule_summary(self) -> list[dict]:
        """Return a summary of all registered rules for API/dashboard."""
        return [
            {
                "rule_id": rule.rule_id,
                "rule_name": rule.rule_name,
                "description": rule.description,
                "severity": rule.severity.value,
                "priority": rule.priority,
                "enabled": rule.enabled,
            }
            for rule in self.engine.rules
        ]


# ======================================================================
# Helpers
# ======================================================================


def _orm_list_to_schemas(orm_objects: list) -> list[ObservationRead]:
    """Convert a list of ORM Observation objects to Pydantic schemas.

    Silently drops objects that fail validation (e.g. missing fields).
    """
    schemas: list[ObservationRead] = []
    for obj in orm_objects:
        try:
            schemas.append(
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
    return schemas

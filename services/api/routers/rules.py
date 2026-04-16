"""Rules engine endpoints — rule listing, stats, toggle, and delta access."""

from __future__ import annotations

import json
import logging

from fastapi import APIRouter, Depends, HTTPException
from pydantic import BaseModel
from sqlalchemy.ext.asyncio import AsyncSession

from services.api.auth import Role, get_current_user, require_role
from services.api.deps import get_db, get_redis

logger = logging.getLogger(__name__)
router = APIRouter(prefix="/api/v1/rules", tags=["rules"])

# Module-level pipeline instance (lazy-initialised on first request)
_pipeline = None


def _get_pipeline():
    """Lazy singleton — avoids circular imports at module load time."""
    global _pipeline
    if _pipeline is None:
        from services.rules_engine.pipeline import RulesPipeline

        _pipeline = RulesPipeline()
    return _pipeline


# ---- Response models ----


class RuleSummary(BaseModel):
    rule_id: str
    rule_name: str
    description: str
    severity: str
    priority: int
    enabled: bool


class RuleToggleResponse(BaseModel):
    rule_id: str
    enabled: bool


class EvalStats(BaseModel):
    sweep_id: str | None = None
    observations_evaluated: int = 0
    rules_evaluated: int = 0
    matches_found: int = 0
    events_created: int = 0
    delta_records: int = 0
    duration_seconds: float = 0.0
    matches_by_tier: dict[str, int] = {}


class DeltaSummary(BaseModel):
    current_sweep_id: str
    previous_sweep_id: str | None = None
    new_observations: int = 0
    disappeared_observations: int = 0
    source_deltas: dict = {}
    region_deltas: dict = {}
    records: list[dict] = []


# ---- Endpoints ----


@router.get("/", response_model=list[RuleSummary],
            summary="List all rules",
            description="List all deterministic rules with enabled/disabled state, severity, and evaluation priority.")
async def list_rules(_user: dict = Depends(get_current_user)) -> list[RuleSummary]:
    pipeline = _get_pipeline()
    return [RuleSummary(**r) for r in pipeline.get_rule_summary()]


@router.get("/stats", response_model=EvalStats,
            summary="Latest evaluation stats",
            description="Most recent rules evaluation statistics from Redis, including match counts by tier.")
async def get_latest_stats() -> EvalStats:
    """Return the most recent rules evaluation statistics.

    Stats are persisted to Redis after each evaluation by the sweep runner.
    """
    try:
        r = await get_redis()
        raw = await r.get("rules:latest_stats")
        if raw:
            return EvalStats(**json.loads(raw))
    except Exception:
        pass

    return EvalStats()


@router.post("/{rule_id}/toggle", response_model=RuleToggleResponse,
             summary="Toggle rule enabled/disabled",
             description="Flip the enabled state of a rule. Allows operators to silence noisy rules without restart.",
             responses={404: {"description": "Rule not found"}})
async def toggle_rule(rule_id: str, _user: dict = Depends(require_role(Role.OPERATOR))) -> RuleToggleResponse:
    """Enable or disable a rule by ID.

    Allows operators to silence noisy rules without a restart.
    """
    pipeline = _get_pipeline()

    for rule in pipeline.engine.rules:
        if rule.rule_id == rule_id:
            rule.enabled = not rule.enabled
            logger.info(
                "Rule %s toggled to %s",
                rule_id,
                "enabled" if rule.enabled else "disabled",
            )
            return RuleToggleResponse(rule_id=rule_id, enabled=rule.enabled)

    raise HTTPException(status_code=404, detail=f"Rule '{rule_id}' not found")


@router.get("/delta/latest", response_model=DeltaSummary,
            summary="Latest sweep delta",
            description="Most recent cross-sweep delta showing new/disappeared observations and per-source changes.")
async def get_latest_delta() -> DeltaSummary:
    """Return the most recent sweep delta.

    The delta is persisted to Redis after each rules evaluation cycle.
    """
    try:
        r = await get_redis()
        raw = await r.get("rules:latest_delta")
        if raw:
            return DeltaSummary(**json.loads(raw))
    except Exception:
        pass

    return DeltaSummary(current_sweep_id="none")

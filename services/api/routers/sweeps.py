"""Sweep record endpoints — ingestion cycle history and delta queries."""

from __future__ import annotations

import logging
from datetime import datetime
from uuid import uuid4

from fastapi import APIRouter, BackgroundTasks, Depends, HTTPException, Query
from pydantic import BaseModel
from sqlalchemy.ext.asyncio import AsyncSession

from services.api.auth import Role, get_current_user, require_role
from services.api.deps import get_db
from services.db import repository as repo
from services.db.engine import async_session_factory

logger = logging.getLogger(__name__)
router = APIRouter(prefix="/api/v1/sweeps", tags=["sweeps"])


class SweepSummary(BaseModel):
    sweep_id: str
    started_at: datetime
    completed_at: datetime | None = None
    sources_queried: list[str]
    sources_succeeded: list[str] = []
    sources_failed: list[str] = []
    observation_count: int = 0


class SweepDelta(BaseModel):
    sweep_id: str
    previous_sweep_id: str | None
    new_observations: int
    updated_observations: int
    new_events_generated: int


class TriggerResponse(BaseModel):
    sweep_id: str
    status: str


def _orm_to_summary(rec) -> SweepSummary:
    return SweepSummary(
        sweep_id=rec.sweep_id,
        started_at=rec.started_at,
        completed_at=rec.completed_at,
        sources_queried=rec.sources_queried or [],
        sources_succeeded=rec.sources_succeeded or [],
        sources_failed=rec.sources_failed or [],
        observation_count=rec.observation_count,
    )


@router.get("/", response_model=list[SweepSummary],
            summary="List recent sweeps",
            description="List ingestion sweep cycles with per-source success/failure and total observation counts. Newest first.")
async def list_sweeps(
    limit: int = Query(20, ge=1, le=100, description="Maximum sweeps to return"),
    offset: int = Query(0, ge=0, description="Pagination offset"),
    _user: dict = Depends(get_current_user),
    db: AsyncSession = Depends(get_db),
) -> list[SweepSummary]:
    rows = await repo.get_recent_sweeps(db, limit=limit)
    return [_orm_to_summary(r) for r in rows]


@router.get("/{sweep_id}", response_model=SweepSummary,
            summary="Get sweep by ID",
            responses={404: {"description": "Sweep not found"}})
async def get_sweep(
    sweep_id: str,
    _user: dict = Depends(get_current_user),
    db: AsyncSession = Depends(get_db),
) -> SweepSummary:
    """Retrieve a single sweep record with source success/failure lists and observation count."""
    rec = await repo.get_sweep_by_id(db, sweep_id)
    if rec is None:
        raise HTTPException(status_code=404, detail="Sweep not found")
    return _orm_to_summary(rec)


@router.get("/{sweep_id}/delta", response_model=SweepDelta,
            summary="Sweep delta analysis",
            description="Compare observation counts between this sweep and the previous one (Crucix delta pattern).",
            responses={404: {"description": "Sweep not found"}})
async def get_sweep_delta(
    sweep_id: str,
    _user: dict = Depends(get_current_user),
    db: AsyncSession = Depends(get_db),
) -> SweepDelta:
    """Compute the delta between this sweep and the previous one.

    Compares observation counts by source type between this sweep and the
    immediately preceding sweep (Crucix delta pattern).
    """
    current = await repo.get_sweep_by_id(db, sweep_id)
    if current is None:
        raise HTTPException(status_code=404, detail="Sweep not found")

    # Find the previous sweep
    all_sweeps = await repo.get_recent_sweeps(db, limit=50)
    prev = None
    found_current = False
    for s in all_sweeps:
        if found_current:
            prev = s
            break
        if s.sweep_id == sweep_id:
            found_current = True

    # Count observations in each sweep
    current_count = await repo.count_observations(db, sweep_id=sweep_id)
    prev_count = 0
    if prev:
        prev_count = await repo.count_observations(db, sweep_id=prev.sweep_id)

    return SweepDelta(
        sweep_id=sweep_id,
        previous_sweep_id=prev.sweep_id if prev else None,
        new_observations=max(current_count - prev_count, 0),
        updated_observations=0,
        new_events_generated=0,
    )


@router.post("/trigger", response_model=TriggerResponse, status_code=202,
             summary="Trigger manual sweep",
             description="Manually trigger a full ingestion sweep cycle. The sweep runs asynchronously in the background. "
                         "Returns immediately with a sweep_id for tracking.")
async def trigger_sweep(
    background_tasks: BackgroundTasks,
    _user: dict = Depends(require_role(Role.OPERATOR)),
    db: AsyncSession = Depends(get_db),
) -> TriggerResponse:
    sweep_id = f"sweep-manual-{uuid4().hex[:8]}"

    background_tasks.add_task(_run_sweep_background, sweep_id)

    return TriggerResponse(sweep_id=sweep_id, status="running")


async def _run_sweep_background(sweep_id: str) -> None:
    """Execute a full sweep in the background."""
    try:
        from services.sources.runner import SweepRunner

        runner = SweepRunner()
        sources = runner._build_sources()

        from services.sources.sweep import SweepOrchestrator
        orchestrator = SweepOrchestrator(sources)
        result = await orchestrator.run_sweep()

        # Persist results
        async with async_session_factory() as session:
            await repo.insert_sweep_record(
                session, sweep_id=sweep_id, sources_queried=result.sources_queried
            )

            if result.observations:
                for obs in result.observations:
                    obs.sweep_id = sweep_id
                await repo.insert_observations_batch(session, result.observations)

            await repo.complete_sweep_record(
                session,
                sweep_id=sweep_id,
                sources_succeeded=result.sources_succeeded,
                sources_failed=result.sources_failed,
                observation_count=result.observation_count,
            )
            await session.commit()

        await orchestrator.close_all()
        logger.info("Background sweep %s complete: %d observations", sweep_id, result.observation_count)

    except Exception as exc:
        logger.error("Background sweep %s failed: %s", sweep_id, exc, exc_info=True)

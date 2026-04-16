"""Workflow endpoints — formal alert acknowledgment with operator audit trail."""

from __future__ import annotations

from datetime import datetime, timezone
from uuid import UUID

from fastapi import APIRouter, Depends, HTTPException, Query, Request
from pydantic import BaseModel
from sqlalchemy.ext.asyncio import AsyncSession

from services.api.audit import get_audit_logger
from services.api.auth import Role, get_current_user, require_role
from services.api.deps import get_db
from services.db import repository as repo

router = APIRouter(prefix="/api/v1/workflow", tags=["workflow"])


# ---------------------------------------------------------------------------
# Request/response models
# ---------------------------------------------------------------------------

class AcknowledgeRequest(BaseModel):
    operator_id: str


class ReviewRequest(BaseModel):
    operator_id: str
    verdict: str  # confirmed, dismissed, escalated
    notes: str = ""


class AuditEntry(BaseModel):
    audit_id: UUID
    event_id: UUID
    action: str
    operator_id: str
    timestamp: datetime
    previous_status: str | None = None
    new_status: str | None = None
    notes: str | None = None


class QueueItem(BaseModel):
    event_id: UUID
    event_type_candidate: str
    alert_tier: str
    status: str
    confidence_score: float
    created_at: datetime
    explanation_summary: str | None = None
    source_count: int = 1


class WorkflowStats(BaseModel):
    pending_count: int
    reviewed_today: int
    avg_review_hours: float
    operator_activity: dict[str, int]


# ---------------------------------------------------------------------------
# Allowed transitions
# ---------------------------------------------------------------------------

TRANSITIONS = {
    "tentative": {"under_review"},
    "under_review": {"reviewed", "dismissed", "confirmed_historical_match", "escalated"},
    "escalated": {"reviewed", "dismissed", "confirmed_historical_match"},
}

VERDICT_MAP = {
    "confirmed": "confirmed_historical_match",
    "dismissed": "dismissed",
    "escalated": "escalated",
}


# ---------------------------------------------------------------------------
# Endpoints
# ---------------------------------------------------------------------------


@router.post("/events/{event_id}/acknowledge", response_model=AuditEntry,
             summary="Acknowledge an event",
             description="Move event from tentative to under_review. Records the operator taking ownership.",
             responses={404: {"description": "Event not found"}, 409: {"description": "Invalid state transition"}})
async def acknowledge_event(
    event_id: UUID,
    body: AcknowledgeRequest,
    request: Request,
    user: dict = Depends(require_role(Role.OPERATOR)),
    db: AsyncSession = Depends(get_db),
):
    event = await repo.get_candidate_event_by_id(db, event_id)
    if event is None:
        raise HTTPException(404, "Event not found")

    if event.status != "tentative":
        raise HTTPException(409, f"Cannot acknowledge event in '{event.status}' state (must be 'tentative')")

    prev = event.status
    await repo.update_event_status(db, event_id, "under_review")

    audit_id = await repo.insert_audit_entry(
        db,
        event_id=event_id,
        action="acknowledged",
        operator_id=body.operator_id,
        previous_status=prev,
        new_status="under_review",
    )

    await db.commit()

    await get_audit_logger().log_workflow(
        "acknowledge",
        user=user["user"],
        event_id=str(event_id),
        detail={"operator_id": body.operator_id, "previous_status": prev},
        request=request,
    )

    trail = await repo.get_audit_trail(db, event_id)
    entry = next(e for e in trail if e.audit_id == audit_id)
    return _audit_to_response(entry)


@router.post("/events/{event_id}/review", response_model=AuditEntry,
             summary="Review an event",
             description="Submit a verdict (confirmed/dismissed/escalated) with notes. "
                         "Event must be in under_review or escalated state.",
             responses={404: {"description": "Event not found"}, 409: {"description": "Invalid state transition"}})
async def review_event(
    event_id: UUID,
    body: ReviewRequest,
    request: Request,
    user: dict = Depends(require_role(Role.OPERATOR)),
    db: AsyncSession = Depends(get_db),
):
    event = await repo.get_candidate_event_by_id(db, event_id)
    if event is None:
        raise HTTPException(404, "Event not found")

    new_status = VERDICT_MAP.get(body.verdict)
    if not new_status:
        raise HTTPException(422, f"Invalid verdict: {body.verdict}. Use: confirmed, dismissed, escalated")

    allowed = TRANSITIONS.get(event.status, set())
    if new_status not in allowed:
        raise HTTPException(409, f"Cannot transition from '{event.status}' to '{new_status}'")

    prev = event.status
    await repo.update_event_status(db, event_id, new_status, operator_notes=body.notes or None)

    audit_id = await repo.insert_audit_entry(
        db,
        event_id=event_id,
        action=f"reviewed_{body.verdict}",
        operator_id=body.operator_id,
        previous_status=prev,
        new_status=new_status,
        notes=body.notes or None,
    )

    await db.commit()

    await get_audit_logger().log_workflow(
        body.verdict,
        user=user["user"],
        event_id=str(event_id),
        detail={
            "operator_id": body.operator_id,
            "verdict": body.verdict,
            "previous_status": prev,
            "new_status": new_status,
            "notes": body.notes,
        },
        request=request,
    )

    trail = await repo.get_audit_trail(db, event_id)
    entry = next(e for e in trail if e.audit_id == audit_id)
    return _audit_to_response(entry)


@router.get("/events/{event_id}/audit", response_model=list[AuditEntry],
            summary="Event audit trail",
            description="Full chronological audit trail of all operator actions on an event.",
            responses={404: {"description": "Event not found"}})
async def get_event_audit(
    event_id: UUID,
    _user: dict = Depends(get_current_user),
    db: AsyncSession = Depends(get_db),
):
    event = await repo.get_candidate_event_by_id(db, event_id)
    if event is None:
        raise HTTPException(404, "Event not found")

    trail = await repo.get_audit_trail(db, event_id)
    return [_audit_to_response(e) for e in trail]


@router.get("/queue", response_model=list[QueueItem],
            summary="Review queue",
            description="Events awaiting review, sorted by FLASH first then oldest. "
                        "Excludes dismissed and confirmed events.")
async def get_review_queue(
    limit: int = Query(100, ge=1, le=500, description="Maximum items"),
    _user: dict = Depends(get_current_user),
    db: AsyncSession = Depends(get_db),
):
    events = await repo.get_review_queue(db, limit=limit)
    return [
        QueueItem(
            event_id=e.event_id,
            event_type_candidate=e.event_type_candidate,
            alert_tier=e.alert_tier,
            status=e.status,
            confidence_score=e.confidence_score,
            created_at=e.created_at,
            explanation_summary=e.explanation_summary,
            source_count=e.source_count,
        )
        for e in events
    ]


@router.get("/stats", response_model=WorkflowStats,
            summary="Workflow statistics",
            description="Pending count, reviewed today, average review time, operator activity breakdown.")
async def get_workflow_stats(
    _user: dict = Depends(get_current_user),
    db: AsyncSession = Depends(get_db),
):
    return WorkflowStats(**await repo.get_workflow_stats(db))


# ---------------------------------------------------------------------------
# Helpers
# ---------------------------------------------------------------------------

def _audit_to_response(entry) -> AuditEntry:
    return AuditEntry(
        audit_id=entry.audit_id,
        event_id=entry.event_id,
        action=entry.action,
        operator_id=entry.operator_id,
        timestamp=entry.timestamp,
        previous_status=entry.previous_status,
        new_status=entry.new_status,
        notes=entry.notes,
    )

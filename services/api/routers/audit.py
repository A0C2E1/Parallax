"""Audit log query endpoints.

Read-only access to the system-wide audit log for security review
and compliance. All endpoints require admin role.
"""

from __future__ import annotations

import logging
from datetime import datetime

from fastapi import APIRouter, Depends, Query
from pydantic import BaseModel
from sqlalchemy.ext.asyncio import AsyncSession

from services.api.audit import get_audit_logger
from services.api.auth import Role, require_role
from services.api.deps import get_db

logger = logging.getLogger(__name__)
router = APIRouter(prefix="/api/v1/audit", tags=["audit"])


# ---------------------------------------------------------------------------
# Response models
# ---------------------------------------------------------------------------


class AuditEntry(BaseModel):
    audit_id: str
    timestamp: str | None = None
    action: str
    user: str
    role: str
    resource_type: str = ""
    resource_id: str = ""
    success: bool = True
    client_ip: str = ""
    method: str = ""
    path: str = ""
    detail: dict = {}


class AuditSummary(BaseModel):
    period_hours: int
    total_events: int
    failure_count: int
    events_per_hour: list[dict]
    top_actions: list[dict]
    top_users: list[dict]


# ---------------------------------------------------------------------------
# Endpoints
# ---------------------------------------------------------------------------


@router.get(
    "/",
    response_model=list[AuditEntry],
    summary="Query audit log",
    description="Search the audit log with optional filters. Results are "
    "returned newest-first. Admin only.",
)
async def query_audit_log(
    user: str | None = Query(None, description="Filter by username"),
    action: str | None = Query(None, description="Filter by action (substring match)"),
    resource_type: str | None = Query(None, description="Filter by resource type"),
    time_start: datetime | None = Query(None, description="Start of time range (ISO-8601)"),
    time_end: datetime | None = Query(None, description="End of time range (ISO-8601)"),
    success: bool | None = Query(None, description="Filter by success/failure"),
    limit: int = Query(100, ge=1, le=1000, description="Max results"),
    offset: int = Query(0, ge=0, description="Pagination offset"),
    _admin: dict = Depends(require_role(Role.ADMIN)),
    db: AsyncSession = Depends(get_db),
):
    audit = get_audit_logger()
    rows = await audit.query(
        db,
        user=user,
        action=action,
        resource_type=resource_type,
        time_start=time_start,
        time_end=time_end,
        success=success,
        limit=limit,
        offset=offset,
    )
    return [AuditEntry(**r) for r in rows]


@router.get(
    "/summary",
    response_model=AuditSummary,
    summary="Audit statistics",
    description="Aggregated audit metrics: events per hour, top actions, "
    "top users, and failure count. Admin only.",
)
async def audit_summary(
    hours: int = Query(24, ge=1, le=720, description="Lookback window in hours"),
    _admin: dict = Depends(require_role(Role.ADMIN)),
    db: AsyncSession = Depends(get_db),
):
    audit = get_audit_logger()
    return await audit.get_summary(db, hours=hours)

"""Comprehensive audit logging for Orbital SIGINT Systems.

Records all security-relevant and state-changing operations:

- Authentication events (login, failed auth, key creation/revocation)
- State-changing API calls (POST, PUT, PATCH, DELETE)
- Operator workflow actions (acknowledge, review, dismiss, escalate)
- Data exports and archive operations
- Administrative actions (key management, system config)

Audit records are stored in the ``audit_log`` table in PostgreSQL.
Operators cannot delete audit records — only admins can purge, and
the purge itself is recorded.

The :class:`AuditMiddleware` automatically captures all mutation requests.
Services can also call :meth:`AuditLogger.log` directly for fine-grained
events (e.g., auth failures, explicit exports).
"""

from __future__ import annotations

import json
import logging
import os
import uuid
from datetime import datetime, timezone

from fastapi import Request
from starlette.middleware.base import BaseHTTPMiddleware


logger = logging.getLogger("audit")

# ---------------------------------------------------------------------------
# Audit logger
# ---------------------------------------------------------------------------


class AuditLogger:
    """Records audit events to PostgreSQL and the structured log stream.

    Every public method catches its own exceptions — audit failures never
    crash the pipeline.
    """

    def __init__(self):
        self.enabled: bool = (
            os.environ.get("AUDIT_LOGGING_ENABLED", "true").lower() == "true"
        )

    # ------------------------------------------------------------------
    # Core logging
    # ------------------------------------------------------------------

    async def log(
        self,
        action: str,
        *,
        user: str = "anonymous",
        role: str = "viewer",
        resource_type: str = "",
        resource_id: str = "",
        detail: dict | None = None,
        request: Request | None = None,
        success: bool = True,
    ) -> None:
        """Record an audit event.

        Args:
            action:        Human-readable action label (e.g. ``"key.create"``).
            user:          Username performing the action.
            role:          Role of the user.
            resource_type: Type of resource affected (e.g. ``"event"``, ``"key"``).
            resource_id:   ID of the specific resource, if applicable.
            detail:        Arbitrary metadata dict stored as JSONB.
            request:       The originating FastAPI request (for IP, UA, path).
            success:       Whether the action succeeded.
        """
        if not self.enabled:
            return

        audit_id = str(uuid.uuid4())
        now = datetime.now(timezone.utc)
        client_ip = self._get_client_ip(request) if request else None
        user_agent = (
            request.headers.get("user-agent", "")[:200] if request else None
        )
        method = request.method if request else None
        path = str(request.url.path) if request else None

        # Persist to database
        try:
            from sqlalchemy import text as sa_text

            from services.db.engine import async_session_factory

            async with async_session_factory() as session:
                await session.execute(
                    sa_text(
                        "INSERT INTO audit_log "
                        "(audit_id, timestamp, action, username, role, "
                        " resource_type, resource_id, success, "
                        " client_ip, user_agent, method, path, detail) "
                        "VALUES "
                        "(:aid, :ts, :action, :user, :role, "
                        " :rtype, :rid, :success, "
                        " :cip, :ua, :method, :path, :detail::jsonb)"
                    ),
                    {
                        "aid": audit_id,
                        "ts": now,
                        "action": action[:200],
                        "user": user[:100],
                        "role": role[:20],
                        "rtype": resource_type[:100],
                        "rid": resource_id[:100],
                        "success": success,
                        "cip": (client_ip or "")[:45],
                        "ua": (user_agent or "")[:200],
                        "method": (method or "")[:10],
                        "path": (path or "")[:500],
                        "detail": json.dumps(detail or {}, default=str),
                    },
                )
                await session.commit()
        except Exception as exc:
            # Audit logging failure must never crash the system
            logger.error("Audit log write failed: %s", exc)

        # Also emit to structured log stream
        log_level = logging.INFO if success else logging.WARNING
        logger.log(
            log_level,
            "AUDIT: %s by %s (%s) on %s/%s [%s]",
            action,
            user,
            role,
            resource_type or "-",
            resource_id or "-",
            "OK" if success else "FAIL",
        )

    # ------------------------------------------------------------------
    # Convenience methods for common event categories
    # ------------------------------------------------------------------

    async def log_auth(
        self,
        action: str,
        *,
        user: str = "anonymous",
        request: Request | None = None,
        success: bool = True,
        detail: dict | None = None,
    ) -> None:
        """Log an authentication event (login, failure, key management)."""
        await self.log(
            action=f"auth.{action}",
            user=user,
            role="",
            resource_type="auth",
            detail=detail,
            request=request,
            success=success,
        )

    async def log_workflow(
        self,
        action: str,
        *,
        user: str,
        event_id: str,
        detail: dict | None = None,
        request: Request | None = None,
    ) -> None:
        """Log an operator workflow action (acknowledge, review, escalate)."""
        await self.log(
            action=f"workflow.{action}",
            user=user,
            resource_type="event",
            resource_id=event_id,
            detail=detail,
            request=request,
        )

    async def log_export(
        self,
        *,
        user: str,
        export_type: str,
        detail: dict | None = None,
        request: Request | None = None,
    ) -> None:
        """Log a data export or archive operation."""
        await self.log(
            action=f"export.{export_type}",
            user=user,
            resource_type="archive",
            detail=detail,
            request=request,
        )

    async def log_admin(
        self,
        action: str,
        *,
        user: str,
        resource_type: str = "system",
        resource_id: str = "",
        detail: dict | None = None,
        request: Request | None = None,
    ) -> None:
        """Log an administrative action."""
        await self.log(
            action=f"admin.{action}",
            user=user,
            resource_type=resource_type,
            resource_id=resource_id,
            detail=detail,
            request=request,
        )

    # ------------------------------------------------------------------
    # Query helpers (for the /audit router)
    # ------------------------------------------------------------------

    async def query(
        self,
        session,
        *,
        user: str | None = None,
        action: str | None = None,
        resource_type: str | None = None,
        time_start: datetime | None = None,
        time_end: datetime | None = None,
        success: bool | None = None,
        limit: int = 100,
        offset: int = 0,
    ) -> list[dict]:
        """Query the audit log with optional filters."""
        from sqlalchemy import text as sa_text

        conditions = ["1=1"]
        params: dict = {"lim": limit, "off": offset}

        if user:
            conditions.append("username = :user")
            params["user"] = user
        if action:
            conditions.append("action ILIKE :action")
            params["action"] = f"%{action}%"
        if resource_type:
            conditions.append("resource_type = :rtype")
            params["rtype"] = resource_type
        if time_start:
            conditions.append("timestamp >= :ts")
            params["ts"] = time_start
        if time_end:
            conditions.append("timestamp <= :te")
            params["te"] = time_end
        if success is not None:
            conditions.append("success = :success")
            params["success"] = success

        where = " AND ".join(conditions)
        result = await session.execute(
            sa_text(
                f"SELECT audit_id, timestamp, action, username, role, "
                f"       resource_type, resource_id, success, "
                f"       client_ip, method, path, detail "
                f"FROM audit_log "
                f"WHERE {where} "
                f"ORDER BY timestamp DESC "
                f"LIMIT :lim OFFSET :off"
            ),
            params,
        )

        return [
            {
                "audit_id": r.audit_id,
                "timestamp": r.timestamp.isoformat() if r.timestamp else None,
                "action": r.action,
                "user": r.username,
                "role": r.role,
                "resource_type": r.resource_type or "",
                "resource_id": r.resource_id or "",
                "success": r.success,
                "client_ip": r.client_ip or "",
                "method": r.method or "",
                "path": r.path or "",
                "detail": r.detail if isinstance(r.detail, dict) else {},
            }
            for r in result.fetchall()
        ]

    async def get_summary(self, session, hours: int = 24) -> dict:
        """Get audit statistics for the dashboard.

        Returns events per hour, top actions, and top users over the
        last *hours* hours.
        """
        from sqlalchemy import text as sa_text

        cutoff = datetime.now(timezone.utc).replace(
            minute=0, second=0, microsecond=0,
        )

        # Events per hour
        hourly_result = await session.execute(
            sa_text(
                "SELECT date_trunc('hour', timestamp) AS hour, "
                "       COUNT(*) AS count "
                "FROM audit_log "
                "WHERE timestamp >= :cutoff - INTERVAL ':hours hours' "
                "GROUP BY hour ORDER BY hour"
            ).bindparams(cutoff=cutoff, hours=hours),
        )
        events_per_hour = [
            {"hour": r.hour.isoformat(), "count": r.count}
            for r in hourly_result.fetchall()
        ]

        # Top actions
        actions_result = await session.execute(
            sa_text(
                "SELECT action, COUNT(*) AS count "
                "FROM audit_log "
                "WHERE timestamp >= NOW() - INTERVAL ':hours hours' "
                "GROUP BY action ORDER BY count DESC LIMIT 10"
            ).bindparams(hours=hours),
        )
        top_actions = [
            {"action": r.action, "count": r.count}
            for r in actions_result.fetchall()
        ]

        # Top users
        users_result = await session.execute(
            sa_text(
                "SELECT username, COUNT(*) AS count "
                "FROM audit_log "
                "WHERE timestamp >= NOW() - INTERVAL ':hours hours' "
                "GROUP BY username ORDER BY count DESC LIMIT 10"
            ).bindparams(hours=hours),
        )
        top_users = [
            {"user": r.username, "count": r.count}
            for r in users_result.fetchall()
        ]

        # Failure count
        failures_result = await session.execute(
            sa_text(
                "SELECT COUNT(*) AS count FROM audit_log "
                "WHERE timestamp >= NOW() - INTERVAL ':hours hours' "
                "AND success = FALSE"
            ).bindparams(hours=hours),
        )
        failure_count = failures_result.scalar() or 0

        # Total count
        total_result = await session.execute(
            sa_text(
                "SELECT COUNT(*) AS count FROM audit_log "
                "WHERE timestamp >= NOW() - INTERVAL ':hours hours'"
            ).bindparams(hours=hours),
        )
        total_count = total_result.scalar() or 0

        return {
            "period_hours": hours,
            "total_events": total_count,
            "failure_count": failure_count,
            "events_per_hour": events_per_hour,
            "top_actions": top_actions,
            "top_users": top_users,
        }

    # ------------------------------------------------------------------
    # Helpers
    # ------------------------------------------------------------------

    @staticmethod
    def _get_client_ip(request: Request) -> str:
        """Extract client IP, respecting X-Forwarded-For from reverse proxies."""
        forwarded = request.headers.get("x-forwarded-for")
        if forwarded:
            return forwarded.split(",")[0].strip()
        if request.client:
            return request.client.host
        return "unknown"


# ---------------------------------------------------------------------------
# Singleton
# ---------------------------------------------------------------------------

_audit_logger: AuditLogger | None = None


def get_audit_logger() -> AuditLogger:
    """Return the module-level AuditLogger singleton."""
    global _audit_logger
    if _audit_logger is None:
        _audit_logger = AuditLogger()
    return _audit_logger


# ---------------------------------------------------------------------------
# Middleware
# ---------------------------------------------------------------------------


class AuditMiddleware(BaseHTTPMiddleware):
    """Automatically audit all state-changing API requests.

    Captures POST, PUT, PATCH, and DELETE calls (excluding health/docs
    endpoints) and records them after the response is generated, so the
    status code is available.

    The middleware reads the user context from ``request.state.user``,
    which should be set by the auth dependency on protected routes.
    For unauthenticated routes it falls back to ``"anonymous"``.
    """

    _AUDITED_METHODS = frozenset({"POST", "PUT", "PATCH", "DELETE"})
    _SKIP_PREFIXES = (
        "/health",
        "/docs",
        "/redoc",
        "/openapi.json",
    )

    async def dispatch(self, request, call_next):
        # Only audit mutations
        if request.method not in self._AUDITED_METHODS:
            return await call_next(request)

        # Skip infrastructure endpoints
        path = request.url.path
        if path.startswith(self._SKIP_PREFIXES):
            return await call_next(request)

        response = await call_next(request)

        # Extract user context (set by auth dependency or middleware)
        user_ctx = getattr(request.state, "user", None) or {}
        user = user_ctx.get("user", "anonymous")
        role = user_ctx.get("role", "unknown")
        if hasattr(role, "value"):
            role = role.value

        success = 200 <= response.status_code < 400

        await get_audit_logger().log(
            action=f"{request.method} {path}",
            user=user,
            role=role,
            resource_type=self._extract_resource_type(path),
            resource_id=self._extract_resource_id(path),
            request=request,
            success=success,
            detail={"status_code": response.status_code},
        )

        return response

    @staticmethod
    def _extract_resource_type(path: str) -> str:
        """Derive resource type from the URL path.

        ``/api/v1/events/123`` -> ``"events"``
        """
        parts = [
            p for p in path.split("/")
            if p and p not in ("api", "v1")
        ]
        return parts[0] if parts else "unknown"

    @staticmethod
    def _extract_resource_id(path: str) -> str:
        """Derive resource ID from the URL path.

        ``/api/v1/events/123`` -> ``"123"``
        """
        parts = [
            p for p in path.split("/")
            if p and p not in ("api", "v1")
        ]
        return parts[1] if len(parts) > 1 else ""

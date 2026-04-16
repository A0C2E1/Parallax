"""API key authentication for Orbital SIGINT Systems.

Authentication model:

- API keys are SHA-256 hashed and stored in PostgreSQL (``api_keys`` table)
- Each key belongs to a named user with a specific role
- Keys are passed via ``X-API-Key`` header or ``?api_key`` query parameter
- Unauthenticated requests get viewer-level read-only access by default
  (configurable: set ``AUTH_REQUIRED=true`` to reject them)

Roles (hierarchical):

- **admin**: full access — create/delete keys, manage system, all mutations
- **operator**: read + write — create events, review alerts, trigger sweeps
- **viewer**: read only — view observations, events, dashboard data

Design decisions:

- No OAuth/JWT complexity — API keys are sufficient for an internal cluster
- Keys are long random strings (32 bytes, base64url-encoded, 43 chars)
- Hashed with SHA-256 before storage — raw key only visible at creation time
- In-memory LRU cache (5-minute TTL) avoids a DB query per request
- Auth can be disabled entirely for development (``AUTH_REQUIRED=false``)
"""

from __future__ import annotations

import hashlib
import logging
import os
import secrets
import time
from datetime import datetime, timezone
from enum import Enum

from fastapi import Depends, HTTPException, Request
from fastapi.security import APIKeyHeader, APIKeyQuery

logger = logging.getLogger("auth")

# ---------------------------------------------------------------------------
# Roles
# ---------------------------------------------------------------------------

_ROLE_HIERARCHY = {"admin": 3, "operator": 2, "viewer": 1}


class Role(str, Enum):
    ADMIN = "admin"
    OPERATOR = "operator"
    VIEWER = "viewer"

    def has_permission(self, required: Role) -> bool:
        """Return True if this role is equal to or higher than *required*."""
        return _ROLE_HIERARCHY.get(self.value, 0) >= _ROLE_HIERARCHY.get(
            required.value, 0,
        )


# ---------------------------------------------------------------------------
# Security schemes (FastAPI auto-documents these in OpenAPI)
# ---------------------------------------------------------------------------

api_key_header = APIKeyHeader(name="X-API-Key", auto_error=False)
api_key_query = APIKeyQuery(name="api_key", auto_error=False)

# ---------------------------------------------------------------------------
# Key utilities
# ---------------------------------------------------------------------------


def generate_api_key() -> str:
    """Generate a cryptographically secure random API key.

    Returns a 43-character base64url string (32 bytes of entropy).
    """
    return secrets.token_urlsafe(32)


def hash_key(raw_key: str) -> str:
    """SHA-256 hash of a raw API key for storage comparison."""
    return hashlib.sha256(raw_key.encode("utf-8")).hexdigest()


# ---------------------------------------------------------------------------
# Auth manager
# ---------------------------------------------------------------------------


class AuthManager:
    """Manages API key authentication with an in-memory LRU cache.

    The cache avoids a database round-trip on every request.  Cache entries
    expire after ``_cache_ttl`` seconds (default 300 = 5 min).
    """

    def __init__(self):
        self.auth_required: bool = (
            os.environ.get("AUTH_REQUIRED", "false").lower() == "true"
        )
        self.default_role = Role.VIEWER
        self._key_cache: dict[str, dict] = {}
        self._cache_ts: dict[str, float] = {}
        self._cache_ttl: float = 300.0

    # ------------------------------------------------------------------
    # Core authenticate
    # ------------------------------------------------------------------

    async def authenticate(self, request: Request) -> dict:
        """Authenticate a request via API key and return a user context dict.

        Returns:
            ``{"user": str, "role": Role, "authenticated": bool,
              "key_id": str | None}``

        Raises:
            HTTPException 401 if auth is required and key is missing/invalid.
        """
        raw_key = (
            request.headers.get("X-API-Key")
            or request.query_params.get("api_key")
        )

        # No key provided
        if not raw_key:
            if self.auth_required:
                raise HTTPException(
                    status_code=401,
                    detail="API key required (X-API-Key header or api_key param)",
                )
            return self._anonymous()

        key_hash = hash_key(raw_key)

        # Check in-memory cache
        cached = self._get_cached(key_hash)
        if cached is not None:
            return cached

        # Database lookup
        key_data = await self._lookup_key(key_hash)
        if key_data is None:
            raise HTTPException(status_code=401, detail="Invalid API key")

        if key_data.get("revoked"):
            raise HTTPException(status_code=401, detail="API key has been revoked")

        expires_raw = key_data.get("expires_at")
        if expires_raw:
            expires = (
                datetime.fromisoformat(expires_raw)
                if isinstance(expires_raw, str)
                else expires_raw
            )
            if expires.tzinfo is None:
                expires = expires.replace(tzinfo=timezone.utc)
            if expires < datetime.now(timezone.utc):
                raise HTTPException(status_code=401, detail="API key has expired")

        context = {
            "user": key_data["user_name"],
            "role": Role(key_data["role"]),
            "authenticated": True,
            "key_id": key_data["key_id"],
            "key_prefix": key_data.get("key_prefix", ""),
        }
        self._set_cached(key_hash, context)

        # Record last-used timestamp (fire-and-forget, no await)
        await self._touch_key(key_hash)

        return context

    # ------------------------------------------------------------------
    # Database operations
    # ------------------------------------------------------------------

    async def _lookup_key(self, key_hash: str) -> dict | None:
        """Query the ``api_keys`` table by hash."""
        try:
            from sqlalchemy import text as sa_text

            from services.db.engine import async_session_factory

            async with async_session_factory() as session:
                result = await session.execute(
                    sa_text(
                        "SELECT key_id, key_prefix, user_name, role, "
                        "       revoked, expires_at, last_used_at "
                        "FROM api_keys WHERE key_hash = :hash"
                    ),
                    {"hash": key_hash},
                )
                row = result.fetchone()
                if row is None:
                    return None

                return {
                    "key_id": str(row.key_id),
                    "key_prefix": row.key_prefix or "",
                    "user_name": row.user_name,
                    "role": row.role,
                    "revoked": row.revoked,
                    "expires_at": (
                        row.expires_at.isoformat() if row.expires_at else None
                    ),
                }
        except Exception as exc:
            logger.warning("API key lookup failed: %s", exc)
            return None

    async def _touch_key(self, key_hash: str) -> None:
        """Update the ``last_used_at`` timestamp (best-effort)."""
        try:
            from sqlalchemy import text as sa_text

            from services.db.engine import async_session_factory

            async with async_session_factory() as session:
                await session.execute(
                    sa_text(
                        "UPDATE api_keys SET last_used_at = NOW() "
                        "WHERE key_hash = :hash"
                    ),
                    {"hash": key_hash},
                )
                await session.commit()
        except Exception:
            pass  # Non-critical

    async def create_key(
        self,
        session,
        user_name: str,
        role: str = "viewer",
        description: str = "",
        expires_at: datetime | None = None,
        created_by: str | None = None,
    ) -> tuple[str, str, str]:
        """Create a new API key.

        Args:
            session:     Active DB session.
            user_name:   Human name for the key owner.
            role:        One of ``admin``, ``operator``, ``viewer``.
            description: Optional description of the key's purpose.
            expires_at:  Optional expiry timestamp.
            created_by:  Identifier of who created the key.

        Returns:
            ``(raw_key, key_id, key_prefix)`` — the raw key is only
            returned once.
        """
        from sqlalchemy import text as sa_text

        raw_key = generate_api_key()
        key_hash_val = hash_key(raw_key)
        key_prefix = raw_key[:8]

        result = await session.execute(
            sa_text(
                "INSERT INTO api_keys "
                "(key_hash, key_prefix, user_name, role, description, "
                " expires_at, created_by) "
                "VALUES (:hash, :prefix, :user, :role, :desc, "
                " :expires, :created_by) "
                "RETURNING key_id"
            ),
            {
                "hash": key_hash_val,
                "prefix": key_prefix,
                "user": user_name,
                "role": role,
                "desc": description,
                "expires": expires_at,
                "created_by": created_by,
            },
        )
        row = result.fetchone()
        key_id = str(row.key_id)

        logger.info("API key created: user=%s role=%s id=%s", user_name, role, key_id)
        return raw_key, key_id, key_prefix

    async def revoke_key(self, session, key_id: str) -> bool:
        """Revoke an API key by ID."""
        from sqlalchemy import text as sa_text

        result = await session.execute(
            sa_text(
                "UPDATE api_keys SET revoked = TRUE WHERE key_id = :kid "
                "AND revoked = FALSE"
            ),
            {"kid": key_id},
        )
        revoked = result.rowcount > 0
        if revoked:
            self.invalidate_cache()
            logger.info("API key revoked: %s", key_id)
        return revoked

    async def list_keys(self, session) -> list[dict]:
        """List all API keys (without hashes)."""
        from sqlalchemy import text as sa_text

        result = await session.execute(
            sa_text(
                "SELECT key_id, key_prefix, user_name, role, description, "
                "       revoked, created_at, expires_at, last_used_at, "
                "       created_by "
                "FROM api_keys ORDER BY created_at DESC"
            ),
        )
        return [
            {
                "key_id": str(r.key_id),
                "key_prefix": r.key_prefix or "",
                "user_name": r.user_name,
                "role": r.role,
                "description": r.description or "",
                "revoked": r.revoked,
                "created_at": r.created_at.isoformat() if r.created_at else None,
                "expires_at": r.expires_at.isoformat() if r.expires_at else None,
                "last_used_at": (
                    r.last_used_at.isoformat() if r.last_used_at else None
                ),
                "created_by": r.created_by or "",
            }
            for r in result.fetchall()
        ]

    async def delete_key(self, session, key_id: str) -> bool:
        """Permanently delete an API key."""
        from sqlalchemy import text as sa_text

        result = await session.execute(
            sa_text("DELETE FROM api_keys WHERE key_id = :kid"),
            {"kid": key_id},
        )
        deleted = result.rowcount > 0
        if deleted:
            self.invalidate_cache()
            logger.info("API key deleted: %s", key_id)
        return deleted

    # ------------------------------------------------------------------
    # Cache
    # ------------------------------------------------------------------

    def _anonymous(self) -> dict:
        return {
            "user": "anonymous",
            "role": self.default_role,
            "authenticated": False,
            "key_id": None,
        }

    def _get_cached(self, key_hash: str) -> dict | None:
        if key_hash not in self._key_cache:
            return None
        ts = self._cache_ts.get(key_hash, 0)
        if time.monotonic() - ts > self._cache_ttl:
            del self._key_cache[key_hash]
            del self._cache_ts[key_hash]
            return None
        return self._key_cache[key_hash]

    def _set_cached(self, key_hash: str, data: dict) -> None:
        self._key_cache[key_hash] = data
        self._cache_ts[key_hash] = time.monotonic()

    def invalidate_cache(self) -> None:
        """Clear all cached key lookups."""
        self._key_cache.clear()
        self._cache_ts.clear()


# ---------------------------------------------------------------------------
# Singleton
# ---------------------------------------------------------------------------

_auth_manager: AuthManager | None = None


def get_auth_manager() -> AuthManager:
    """Return the module-level AuthManager singleton."""
    global _auth_manager
    if _auth_manager is None:
        _auth_manager = AuthManager()
    return _auth_manager


# ---------------------------------------------------------------------------
# FastAPI dependencies
# ---------------------------------------------------------------------------


async def get_current_user(request: Request) -> dict:
    """Dependency: authenticate the request and return a user context dict.

    Usage::

        @router.get("/things")
        async def list_things(user: dict = Depends(get_current_user)):
            ...
    """
    return await get_auth_manager().authenticate(request)


def require_role(minimum_role: Role):
    """Dependency factory: enforce a minimum role level.

    Usage::

        @router.post("/dangerous")
        async def danger(user: dict = Depends(require_role(Role.ADMIN))):
            ...
    """

    async def _check(user: dict = Depends(get_current_user)) -> dict:
        user_role = user.get("role", Role.VIEWER)
        if not user_role.has_permission(minimum_role):
            raise HTTPException(
                status_code=403,
                detail=(
                    f"Requires {minimum_role.value} role, "
                    f"you have {user_role.value}"
                ),
            )
        return user

    return _check

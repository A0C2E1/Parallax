"""API key management endpoints.

Provides CRUD for API keys with role-based access control.
Key creation, listing, revocation, rotation, and deletion require admin.
``/me`` is available to any authenticated user.
"""

from __future__ import annotations

import logging
from datetime import datetime, timedelta, timezone

from fastapi import APIRouter, Depends, HTTPException
from pydantic import BaseModel, Field
from sqlalchemy.ext.asyncio import AsyncSession

from services.api.auth import Role, get_auth_manager, get_current_user, require_role
from services.api.deps import get_db

logger = logging.getLogger(__name__)
router = APIRouter(prefix="/api/v1/keys", tags=["auth"])


# ---------------------------------------------------------------------------
# Request / response models
# ---------------------------------------------------------------------------


class CreateKeyRequest(BaseModel):
    user_name: str = Field(..., min_length=1, max_length=100)
    role: str = Field("viewer", pattern="^(admin|operator|viewer)$")
    description: str = ""
    expires_in_days: int | None = Field(
        None, ge=1, le=3650, description="Days until expiry (null = never)",
    )


class CreateKeyResponse(BaseModel):
    key_id: str
    raw_key: str
    key_prefix: str
    user_name: str
    role: str
    expires_at: str | None = None
    message: str = "Store this key securely — it will not be shown again."


class KeyInfo(BaseModel):
    key_id: str
    key_prefix: str
    user_name: str
    role: str
    description: str = ""
    revoked: bool = False
    created_at: str | None = None
    expires_at: str | None = None
    last_used_at: str | None = None
    created_by: str = ""


class RotateKeyResponse(BaseModel):
    new_key_id: str
    raw_key: str
    key_prefix: str
    user_name: str
    role: str
    expires_at: str | None = None
    old_key_revoked: bool = True
    message: str = "Old key revoked. Store the new key securely."


class MeResponse(BaseModel):
    user_name: str
    role: str
    key_prefix: str
    authenticated: bool
    key_id: str | None = None


# ---------------------------------------------------------------------------
# Endpoints
# ---------------------------------------------------------------------------


@router.post(
    "/",
    response_model=CreateKeyResponse,
    status_code=201,
    summary="Create API key",
    description="Generate a new API key. The raw key is returned only once "
    "and cannot be retrieved later. Admin only.",
)
async def create_key(
    body: CreateKeyRequest,
    user: dict = Depends(require_role(Role.ADMIN)),
    db: AsyncSession = Depends(get_db),
):
    expires_at = None
    if body.expires_in_days is not None:
        expires_at = datetime.now(timezone.utc) + timedelta(days=body.expires_in_days)

    manager = get_auth_manager()
    raw_key, key_id, key_prefix = await manager.create_key(
        db,
        user_name=body.user_name,
        role=body.role,
        description=body.description,
        expires_at=expires_at,
        created_by=user.get("user", "admin"),
    )

    return CreateKeyResponse(
        key_id=key_id,
        raw_key=raw_key,
        key_prefix=key_prefix,
        user_name=body.user_name,
        role=body.role,
        expires_at=expires_at.isoformat() if expires_at else None,
    )


@router.get(
    "/",
    response_model=list[KeyInfo],
    summary="List API keys",
    description="List all API keys with metadata. Hashes and raw keys are "
    "never exposed. Admin only.",
)
async def list_keys(
    user: dict = Depends(require_role(Role.ADMIN)),
    db: AsyncSession = Depends(get_db),
):
    manager = get_auth_manager()
    keys = await manager.list_keys(db)
    return [KeyInfo(**k) for k in keys]


@router.delete(
    "/{key_id}",
    summary="Revoke API key",
    description="Soft-revoke a key (sets ``revoked=true``). The key remains "
    "in the database for audit but can no longer authenticate. Admin only.",
    responses={404: {"description": "Key not found or already revoked"}},
)
async def revoke_key(
    key_id: str,
    user: dict = Depends(require_role(Role.ADMIN)),
    db: AsyncSession = Depends(get_db),
):
    manager = get_auth_manager()
    revoked = await manager.revoke_key(db, key_id)
    if not revoked:
        raise HTTPException(404, "Key not found or already revoked")
    return {"revoked": key_id}


@router.post(
    "/{key_id}/rotate",
    response_model=RotateKeyResponse,
    status_code=201,
    summary="Rotate API key",
    description="Revoke the existing key and issue a new one with the same "
    "user and role. Returns the new raw key (shown once). Admin only.",
    responses={404: {"description": "Key not found"}},
)
async def rotate_key(
    key_id: str,
    user: dict = Depends(require_role(Role.ADMIN)),
    db: AsyncSession = Depends(get_db),
):
    from sqlalchemy import text as sa_text

    # Look up the existing key's metadata
    result = await db.execute(
        sa_text(
            "SELECT user_name, role, description, expires_at "
            "FROM api_keys WHERE key_id = :kid AND revoked = FALSE"
        ),
        {"kid": key_id},
    )
    old = result.fetchone()
    if old is None:
        raise HTTPException(404, "Key not found or already revoked")

    manager = get_auth_manager()

    # Revoke old key
    await manager.revoke_key(db, key_id)

    # Create new key with same user/role
    raw_key, new_key_id, key_prefix = await manager.create_key(
        db,
        user_name=old.user_name,
        role=old.role,
        description=old.description or "",
        expires_at=old.expires_at,
        created_by=user.get("user", "admin"),
    )

    return RotateKeyResponse(
        new_key_id=new_key_id,
        raw_key=raw_key,
        key_prefix=key_prefix,
        user_name=old.user_name,
        role=old.role,
        expires_at=old.expires_at.isoformat() if old.expires_at else None,
    )


@router.get(
    "/me",
    response_model=MeResponse,
    summary="Current key info",
    description="Returns the user, role, and key prefix for the API key used "
    "in this request. Any authenticated user.",
)
async def get_me(user: dict = Depends(get_current_user)):
    return MeResponse(
        user_name=user["user"],
        role=user["role"].value if hasattr(user["role"], "value") else user["role"],
        key_prefix=user.get("key_prefix", ""),
        authenticated=user["authenticated"],
        key_id=user.get("key_id"),
    )

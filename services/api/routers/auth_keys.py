"""API key management endpoints.

Provides CRUD for API keys with role-based access control.
Only admins can create, revoke, and list keys.
"""

from __future__ import annotations

import logging
from datetime import datetime

from fastapi import APIRouter, Depends, HTTPException, Query
from pydantic import BaseModel
from sqlalchemy.ext.asyncio import AsyncSession

from services.api.auth import Role, get_auth_manager, get_current_user, require_role
from services.api.deps import get_db

logger = logging.getLogger(__name__)
router = APIRouter(prefix="/api/v1/auth", tags=["auth"])


# ---------------------------------------------------------------------------
# Request / response models
# ---------------------------------------------------------------------------


class CreateKeyRequest(BaseModel):
    user_name: str
    role: str = "viewer"
    description: str = ""
    expires_at: datetime | None = None


class CreateKeyResponse(BaseModel):
    key_id: str
    raw_key: str
    user_name: str
    role: str
    message: str = "Store this key securely — it will not be shown again."


class KeyInfo(BaseModel):
    key_id: str
    user_name: str
    role: str
    description: str = ""
    revoked: bool = False
    created_at: str | None = None
    expires_at: str | None = None
    last_used_at: str | None = None


class WhoAmIResponse(BaseModel):
    user: str
    role: str
    authenticated: bool
    key_id: str | None = None


# ---------------------------------------------------------------------------
# Endpoints
# ---------------------------------------------------------------------------


@router.get(
    "/whoami",
    response_model=WhoAmIResponse,
    summary="Who am I",
    description="Returns the authenticated user, role, and key ID for the "
    "current request. Useful for verifying key validity.",
)
async def whoami(user: dict = Depends(get_current_user)):
    return WhoAmIResponse(
        user=user["user"],
        role=user["role"].value if hasattr(user["role"], "value") else user["role"],
        authenticated=user["authenticated"],
        key_id=user.get("key_id"),
    )


@router.get(
    "/keys",
    response_model=list[KeyInfo],
    summary="List API keys",
    description="List all API keys (without hashes). Admin only.",
)
async def list_keys(
    user: dict = Depends(require_role(Role.ADMIN)),
    db: AsyncSession = Depends(get_db),
):
    manager = get_auth_manager()
    keys = await manager.list_keys(db)
    return [KeyInfo(**k) for k in keys]


@router.post(
    "/keys",
    response_model=CreateKeyResponse,
    status_code=201,
    summary="Create API key",
    description="Generate a new API key. The raw key is returned only once. "
    "Admin only.",
)
async def create_key(
    body: CreateKeyRequest,
    user: dict = Depends(require_role(Role.ADMIN)),
    db: AsyncSession = Depends(get_db),
):
    if body.role not in ("admin", "operator", "viewer"):
        raise HTTPException(400, f"Invalid role: {body.role}")

    manager = get_auth_manager()
    raw_key, key_id = await manager.create_key(
        db,
        user_name=body.user_name,
        role=body.role,
        description=body.description,
        expires_at=body.expires_at,
    )

    return CreateKeyResponse(
        key_id=key_id,
        raw_key=raw_key,
        user_name=body.user_name,
        role=body.role,
    )


@router.post(
    "/keys/{key_id}/revoke",
    summary="Revoke API key",
    description="Revoke an API key by ID. The key remains in the database but "
    "can no longer authenticate. Admin only.",
    responses={404: {"description": "Key not found"}},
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


@router.delete(
    "/keys/{key_id}",
    summary="Delete API key",
    description="Permanently delete an API key. Admin only.",
    responses={404: {"description": "Key not found"}},
)
async def delete_key(
    key_id: str,
    user: dict = Depends(require_role(Role.ADMIN)),
    db: AsyncSession = Depends(get_db),
):
    manager = get_auth_manager()
    deleted = await manager.delete_key(db, key_id)
    if not deleted:
        raise HTTPException(404, "Key not found")
    return {"deleted": key_id}

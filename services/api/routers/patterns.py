"""Pattern library management endpoints."""

from __future__ import annotations

from fastapi import APIRouter, Depends, HTTPException, Query
from pydantic import BaseModel

from services.api.auth import Role, get_current_user, require_role

router = APIRouter(prefix="/api/v1/patterns", tags=["patterns"])


def _get_library():
    from services.correlation.patterns import get_pattern_library
    return get_pattern_library()


class PatternCreate(BaseModel):
    pattern_id: str
    name: str
    description: str
    category: str = "other"
    expected_domains: dict[str, float] = {}
    spatial_type: str = "point"
    typical_radius_km: float = 50.0
    temporal_type: str = "instantaneous"
    typical_duration_hours: float = 1.0
    periodicity_hours: float | None = None
    signal_thresholds: dict = {}


@router.get("/", summary="List all patterns",
            description="All event signatures in the pattern library with match statistics.")
async def list_patterns(_user: dict = Depends(get_current_user)):
    return _get_library().get_all()


@router.get("/{pattern_id}", summary="Get pattern detail",
            responses={404: {"description": "Pattern not found"}})
async def get_pattern(pattern_id: str):
    result = _get_library().get_pattern(pattern_id)
    if result is None:
        raise HTTPException(404, f"Pattern '{pattern_id}' not found")
    return result


@router.post("/", summary="Add custom pattern", status_code=201,
             description="Add a new event signature to the library. Persisted to disk.")
async def create_pattern(body: PatternCreate, _user: dict = Depends(require_role(Role.OPERATOR))):
    from services.correlation.patterns import PatternSignature
    lib = _get_library()
    if lib.get_pattern(body.pattern_id):
        raise HTTPException(409, f"Pattern '{body.pattern_id}' already exists")
    pattern = PatternSignature(**body.model_dump(), created_by="operator")
    lib.add_pattern(pattern)
    return lib.get_pattern(body.pattern_id)


@router.put("/{pattern_id}", summary="Update pattern",
            responses={404: {"description": "Pattern not found"}})
async def update_pattern(pattern_id: str, body: PatternCreate, _user: dict = Depends(require_role(Role.OPERATOR))):
    from services.correlation.patterns import PatternSignature
    lib = _get_library()
    existing = lib.get_pattern(pattern_id)
    if existing is None:
        raise HTTPException(404, f"Pattern '{pattern_id}' not found")
    pattern = PatternSignature(**body.model_dump(), created_by="operator")
    lib.add_pattern(pattern)
    return lib.get_pattern(pattern_id)


@router.delete("/{pattern_id}", summary="Remove pattern",
               responses={404: {"description": "Pattern not found"}})
async def delete_pattern(pattern_id: str, _user: dict = Depends(require_role(Role.OPERATOR))):
    lib = _get_library()
    if not lib.remove_pattern(pattern_id):
        raise HTTPException(404, f"Pattern '{pattern_id}' not found")
    return {"deleted": pattern_id}

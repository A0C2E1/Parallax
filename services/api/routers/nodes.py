"""Sensor node endpoints — cluster health monitoring and heartbeats."""

from __future__ import annotations

from datetime import datetime, timezone

from fastapi import APIRouter, Depends, HTTPException
from pydantic import BaseModel
from sqlalchemy.ext.asyncio import AsyncSession

from services.api.deps import get_db
from services.db import repository as repo
from services.shared.schemas import HealthStatus, SensorNodeRead

router = APIRouter(prefix="/api/v1/nodes", tags=["nodes"])


class HeartbeatPayload(BaseModel):
    software_version: str | None = None
    health_status: HealthStatus = HealthStatus.ONLINE
    metrics: dict | None = None


class HeartbeatResponse(BaseModel):
    node_id: str
    acknowledged_at: datetime


def _orm_to_read(node) -> SensorNodeRead:
    return SensorNodeRead(
        node_id=node.node_id,
        device_type=node.device_type,
        hostname=node.hostname,
        role=node.role or [],
        health_status=node.health_status,
        last_heartbeat=node.last_heartbeat,
        software_version=node.software_version,
    )


@router.get("/", response_model=list[SensorNodeRead],
            summary="List sensor nodes",
            description="All registered sensor nodes (Pi 5 cluster) with health status, last heartbeat, and role assignments.")
async def list_nodes(
    db: AsyncSession = Depends(get_db),
) -> list[SensorNodeRead]:
    rows = await repo.get_all_nodes(db)
    return [_orm_to_read(r) for r in rows]


@router.get("/{node_id}", response_model=SensorNodeRead,
            summary="Get node by ID",
            responses={404: {"description": "Node not found"}})
async def get_node(
    node_id: str,
    db: AsyncSession = Depends(get_db),
) -> SensorNodeRead:
    node = await repo.get_node_by_id(db, node_id)
    if node is None:
        raise HTTPException(status_code=404, detail="Node not found")
    return _orm_to_read(node)


@router.post("/{node_id}/heartbeat", response_model=HeartbeatResponse,
             summary="Receive node heartbeat",
             description="Accept a heartbeat from a sensor node. Updates last_heartbeat and health_status.",
             responses={404: {"description": "Node not registered"}})
async def receive_heartbeat(
    node_id: str,
    body: HeartbeatPayload,
    db: AsyncSession = Depends(get_db),
) -> HeartbeatResponse:
    """Receive a heartbeat from a sensor node.

    Updates the node's last_heartbeat timestamp and sets health_status
    to 'online'. If the node doesn't exist, it will be upserted.
    """
    # Ensure node exists
    existing = await repo.get_node_by_id(db, node_id)
    if existing is None:
        raise HTTPException(status_code=404, detail="Node not registered")

    await repo.update_node_heartbeat(
        db, node_id, software_version=body.software_version
    )

    return HeartbeatResponse(
        node_id=node_id,
        acknowledged_at=datetime.now(timezone.utc),
    )

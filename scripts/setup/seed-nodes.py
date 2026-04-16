"""Seed initial SensorNode records into the database.

Idempotent — skips nodes whose node_id already exists.

Usage:
    python scripts/setup/seed-nodes.py
"""

from __future__ import annotations

import asyncio
import os
import sys

# Ensure project root is on sys.path
sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__)))))

from dotenv import load_dotenv
from sqlalchemy import text
from sqlalchemy.ext.asyncio import AsyncSession, async_sessionmaker, create_async_engine

load_dotenv()

DATABASE_URL = os.getenv(
    "DATABASE_URL",
    "postgresql+asyncpg://orbital:orbital_sigint_2026@localhost:5432/orbital_sigint",
)
if DATABASE_URL.startswith("postgresql://"):
    DATABASE_URL = DATABASE_URL.replace("postgresql://", "postgresql+asyncpg://", 1)

NODES = [
    {
        "node_id": "nexus-master",
        "device_type": "pi5",
        "hostname": "nexus-master",
        "role": ["ingestion", "storage"],
    },
    {
        "node_id": "nexus-ai",
        "device_type": "pi5",
        "hostname": "nexus-ai",
        "role": ["inference"],
    },
    {
        "node_id": "nexus-ai2",
        "device_type": "pi5",
        "hostname": "nexus-ai2",
        "role": ["inference"],
    },
    {
        "node_id": "nexus-storage",
        "device_type": "pi5",
        "hostname": "nexus-storage",
        "role": ["storage"],
    },
    {
        "node_id": "nexus-admin",
        "device_type": "pi500",
        "hostname": "nexus-admin",
        "role": ["ui", "gateway"],
    },
    {
        "node_id": "esp32-csi-01",
        "device_type": "esp32s3",
        "hostname": "esp32-csi-01",
        "role": ["sensor"],
    },
    {
        "node_id": "esp32-csi-02",
        "device_type": "esp32s3",
        "hostname": "esp32-csi-02",
        "role": ["sensor"],
    },
    {
        "node_id": "esp32-csi-03",
        "device_type": "esp32s3",
        "hostname": "esp32-csi-03",
        "role": ["sensor"],
    },
    {
        "node_id": "esp32-csi-04",
        "device_type": "esp32s3",
        "hostname": "esp32-csi-04",
        "role": ["sensor"],
    },
    {
        "node_id": "flipper-zero-01",
        "device_type": "flipper_zero",
        "hostname": "flipper-zero-01",
        "role": ["sensor"],
    },
]


async def seed_nodes() -> None:
    engine = create_async_engine(DATABASE_URL, echo=False)
    session_factory = async_sessionmaker(engine, class_=AsyncSession, expire_on_commit=False)

    async with session_factory() as session:
        for node in NODES:
            # Check if node already exists (idempotent)
            result = await session.execute(
                text("SELECT node_id FROM sensor_nodes WHERE node_id = :nid"),
                {"nid": node["node_id"]},
            )
            if result.scalar() is not None:
                print(f"  Skip (exists): {node['node_id']}")
                continue

            await session.execute(
                text(
                    "INSERT INTO sensor_nodes (node_id, device_type, hostname, role, health_status) "
                    "VALUES (:node_id, :device_type, :hostname, :role, 'offline')"
                ),
                {
                    "node_id": node["node_id"],
                    "device_type": node["device_type"],
                    "hostname": node["hostname"],
                    "role": node["role"],
                },
            )
            print(f"  Added: {node['node_id']} ({node['device_type']}, roles={node['role']})")

        await session.commit()

    await engine.dispose()
    print(f"\nSeeded {len(NODES)} sensor node records.")


if __name__ == "__main__":
    asyncio.run(seed_nodes())

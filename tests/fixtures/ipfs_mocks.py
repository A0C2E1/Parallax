"""Shared IPFS mock fixtures for archival tests.

MockIPFSClient provides an in-memory store that behaves like the real
IPFSClient but never touches the network.  All archival tests should
use this rather than mocking httpx directly.
"""

from __future__ import annotations

import hashlib
import json


class MockIPFSClient:
    """In-memory IPFS mock for unit/integration testing."""

    def __init__(self, *, available: bool = True):
        self.store: dict[str, bytes] = {}
        self.pins: set[str] = set()
        self._available = available
        self._counter = 0
        self._stats: dict = {
            "adds": 0,
            "gets": 0,
            "pins": 0,
            "failures": 0,
            "bytes_stored": 0,
        }

    # -- Health --------------------------------------------------------

    async def is_available(self) -> bool:
        return self._available

    async def get_node_info(self) -> dict:
        if not self._available:
            return {"error": "IPFS not reachable"}
        return {
            "peer_id": "12D3KooWTest...",
            "agent": "kubo/0.27.0/mock",
            "protocols": 5,
            "repo_size_mb": round(sum(len(v) for v in self.store.values()) / 1e6, 1),
            "num_objects": len(self.store),
            "storage_max_mb": 50_000.0,
        }

    # -- Write ---------------------------------------------------------

    async def add_bytes(self, data: bytes, *, pin: bool = True) -> str | None:
        if not self._available:
            self._stats["failures"] += 1
            return None
        cid = "bafk" + hashlib.sha256(data).hexdigest()[:40]
        self.store[cid] = data
        if pin:
            self.pins.add(cid)
        self._counter += 1
        self._stats["adds"] += 1
        self._stats["bytes_stored"] += len(data)
        return cid

    async def add_json(self, obj: dict | list, *, pin: bool = True) -> str | None:
        data = json.dumps(obj, default=str, separators=(",", ":")).encode("utf-8")
        return await self.add_bytes(data, pin=pin)

    # -- Read ----------------------------------------------------------

    async def get_bytes(self, cid: str) -> bytes | None:
        data = self.store.get(cid)
        if data is not None:
            self._stats["gets"] += 1
        else:
            self._stats["failures"] += 1
        return data

    async def get_json(self, cid: str) -> dict | list | None:
        data = self.store.get(cid)
        if data is None:
            self._stats["failures"] += 1
            return None
        self._stats["gets"] += 1
        return json.loads(data)

    # -- Pins ----------------------------------------------------------

    async def pin(self, cid: str) -> bool:
        self.pins.add(cid)
        self._stats["pins"] += 1
        return True

    async def unpin(self, cid: str) -> bool:
        self.pins.discard(cid)
        return True

    async def list_pins(self, pin_type: str = "recursive") -> list[str]:
        return list(self.pins)

    # -- DAG -----------------------------------------------------------

    async def dag_put(self, obj: dict, *, pin: bool = True) -> str | None:
        return await self.add_json(obj, pin=pin)

    async def dag_get(self, cid: str) -> dict | None:
        return await self.get_json(cid)

    # -- Stats ---------------------------------------------------------

    def get_stats(self) -> dict:
        return {
            **self._stats,
            "available": self._available,
            "bytes_stored_mb": round(self._stats["bytes_stored"] / 1e6, 2),
        }

    async def _get_client(self):
        """Stub for code that accesses the internal httpx client."""
        from unittest.mock import AsyncMock, MagicMock

        client = MagicMock()
        resp = MagicMock()
        resp.status_code = 200
        resp.raise_for_status = MagicMock()
        client.post = AsyncMock(return_value=resp)
        return client

    async def close(self) -> None:
        pass

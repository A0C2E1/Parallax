"""IPFS client for Kubo (go-ipfs) HTTP API on nexus-storage.

Kubo runs on nexus-storage (10.0.20.11:5001) and provides:
- Content-addressed storage (CID = hash of content)
- Immutable data: once added, content cannot change without changing CID
- Local pinning: ensures data isn't garbage collected
- DAG API: for structured data (CBOR, JSON)
- Peer discovery: other IPFS nodes can retrieve pinned content

We use the HTTP API rather than the gateway for programmatic access.
All operations are async and have aggressive timeouts — IPFS should never
block the main pipeline.
"""

from __future__ import annotations

import json
import logging
import os
from pathlib import Path

import httpx


# ---------------------------------------------------------------------------
# IPFS client
# ---------------------------------------------------------------------------


class IPFSClient:
    """Async client for the Kubo IPFS HTTP API.

    Default endpoint is ``http://10.0.20.11:5001`` (nexus-storage), overridable
    via the ``IPFS_API_URL`` environment variable or constructor argument.

    Every public method is async and catches its own exceptions — callers never
    need to worry about IPFS errors crashing the pipeline.
    """

    def __init__(
        self,
        api_url: str | None = None,
        timeout_seconds: float = 30.0,
        max_file_size_mb: float = 50.0,
    ):
        self.api_url = (
            api_url
            or os.environ.get("IPFS_API_URL", "http://10.0.20.11:5001")
        )
        self.timeout = timeout_seconds
        self.max_file_size = max_file_size_mb * 1024 * 1024  # bytes
        self.logger = logging.getLogger("ipfs_client")
        self._client: httpx.AsyncClient | None = None
        self._available: bool | None = None
        self._stats: dict = {
            "adds": 0,
            "gets": 0,
            "pins": 0,
            "failures": 0,
            "bytes_stored": 0,
        }

    # ------------------------------------------------------------------
    # Internal helpers
    # ------------------------------------------------------------------

    async def _get_client(self) -> httpx.AsyncClient:
        """Return a reusable async HTTP client, creating one if needed."""
        if self._client is None or self._client.is_closed:
            self._client = httpx.AsyncClient(
                base_url=self.api_url,
                timeout=httpx.Timeout(self.timeout, connect=5.0),
            )
        return self._client

    # ------------------------------------------------------------------
    # Health / discovery
    # ------------------------------------------------------------------

    async def is_available(self) -> bool:
        """Check whether the IPFS daemon is reachable.

        Calls ``/api/v0/id`` which returns the node's peer identity.
        Result is cached in ``self._available`` for quick lookups.
        """
        try:
            client = await self._get_client()
            resp = await client.post("/api/v0/id")
            if resp.status_code == 200:
                data = resp.json()
                self._available = True
                self.logger.debug(
                    "IPFS node: %s...", data.get("ID", "unknown")[:16],
                )
                return True
        except Exception as exc:
            self.logger.debug("IPFS not reachable: %s", exc)

        self._available = False
        return False

    async def get_node_info(self) -> dict:
        """Return IPFS node identity and repository statistics.

        Combines ``/api/v0/id`` (peer identity, agent, protocols) with
        ``/api/v0/repo/stat`` (repo size, object count, storage max).
        """
        try:
            client = await self._get_client()

            id_resp = await client.post("/api/v0/id")
            id_data = id_resp.json() if id_resp.status_code == 200 else {}

            stat_resp = await client.post("/api/v0/repo/stat")
            stat_data = stat_resp.json() if stat_resp.status_code == 200 else {}

            return {
                "peer_id": id_data.get("ID", "")[:16] + "...",
                "agent": id_data.get("AgentVersion", ""),
                "protocols": len(id_data.get("Protocols", [])),
                "repo_size_mb": round(stat_data.get("RepoSize", 0) / 1e6, 1),
                "num_objects": stat_data.get("NumObjects", 0),
                "storage_max_mb": round(
                    stat_data.get("StorageMax", 0) / 1e6, 1,
                ),
            }
        except Exception:
            return {"error": "IPFS not reachable"}

    # ------------------------------------------------------------------
    # Add (write)
    # ------------------------------------------------------------------

    async def add_bytes(self, data: bytes, *, pin: bool = True) -> str | None:
        """Add raw bytes to IPFS.

        Args:
            data: Raw bytes to store.
            pin:  Pin the content so it survives garbage collection.

        Returns:
            CID (Content Identifier) string, or ``None`` on failure.
        """
        if len(data) > self.max_file_size:
            self.logger.warning(
                "Data too large (%.1f MB > %.0f MB limit)",
                len(data) / 1e6,
                self.max_file_size / 1e6,
            )
            return None

        try:
            client = await self._get_client()
            resp = await client.post(
                "/api/v0/add",
                params={"pin": str(pin).lower(), "cid-version": "1"},
                files={"file": ("data", data)},
            )
            resp.raise_for_status()
            result = resp.json()
            cid = result.get("Hash", "")

            self._stats["adds"] += 1
            self._stats["bytes_stored"] += len(data)
            self.logger.debug("Added to IPFS: %s (%d bytes)", cid, len(data))
            return cid

        except Exception as exc:
            self._stats["failures"] += 1
            self.logger.warning("IPFS add failed: %s", exc)
            return None

    async def add_json(
        self, obj: dict | list, *, pin: bool = True,
    ) -> str | None:
        """Serialize *obj* as compact JSON and add it to IPFS."""
        try:
            payload = json.dumps(
                obj, default=str, separators=(",", ":"),
            ).encode("utf-8")
        except (TypeError, ValueError) as exc:
            self.logger.warning("JSON serialization failed: %s", exc)
            return None

        return await self.add_bytes(payload, pin=pin)

    async def add_file(
        self, filepath: str | Path, *, pin: bool = True,
    ) -> str | None:
        """Read *filepath* from disk and add its contents to IPFS."""
        path = Path(filepath)
        if not path.exists():
            self.logger.warning("File not found: %s", filepath)
            return None

        try:
            data = path.read_bytes()
        except OSError as exc:
            self.logger.warning("Cannot read %s: %s", filepath, exc)
            return None

        return await self.add_bytes(data, pin=pin)

    # ------------------------------------------------------------------
    # Get (read)
    # ------------------------------------------------------------------

    async def get_bytes(self, cid: str) -> bytes | None:
        """Retrieve raw content from IPFS by CID.

        Returns the byte payload, or ``None`` if the CID is unreachable
        or the request times out.
        """
        try:
            client = await self._get_client()
            resp = await client.post("/api/v0/cat", params={"arg": cid})
            resp.raise_for_status()
            self._stats["gets"] += 1
            return resp.content

        except Exception as exc:
            self._stats["failures"] += 1
            self.logger.warning("IPFS get failed for %s: %s", cid, exc)
            return None

    async def get_json(self, cid: str) -> dict | list | None:
        """Retrieve content from IPFS and parse it as JSON."""
        data = await self.get_bytes(cid)
        if data is None:
            return None

        try:
            return json.loads(data)
        except json.JSONDecodeError:
            self.logger.warning("CID %s is not valid JSON", cid)
            return None

    # ------------------------------------------------------------------
    # Pin management
    # ------------------------------------------------------------------

    async def pin(self, cid: str) -> bool:
        """Pin *cid* to prevent garbage collection.

        Returns ``True`` on success, ``False`` on any error.
        """
        try:
            client = await self._get_client()
            resp = await client.post("/api/v0/pin/add", params={"arg": cid})
            resp.raise_for_status()
            self._stats["pins"] += 1
            return True
        except Exception as exc:
            self.logger.warning("IPFS pin failed for %s: %s", cid, exc)
            return False

    async def unpin(self, cid: str) -> bool:
        """Remove pin on *cid*, allowing future garbage collection."""
        try:
            client = await self._get_client()
            resp = await client.post("/api/v0/pin/rm", params={"arg": cid})
            resp.raise_for_status()
            return True
        except Exception:
            return False

    async def list_pins(self, pin_type: str = "recursive") -> list[str]:
        """Return CIDs of all pinned objects.

        Args:
            pin_type: One of ``recursive``, ``direct``, or ``all``.
        """
        try:
            client = await self._get_client()
            resp = await client.post(
                "/api/v0/pin/ls", params={"type": pin_type},
            )
            resp.raise_for_status()
            data = resp.json()
            return list(data.get("Keys", {}).keys())
        except Exception as exc:
            self.logger.warning("IPFS pin list failed: %s", exc)
            return []

    # ------------------------------------------------------------------
    # DAG operations (structured data)
    # ------------------------------------------------------------------

    async def dag_put(self, obj: dict, *, pin: bool = True) -> str | None:
        """Store a structured object via the IPFS DAG API (CBOR codec).

        The DAG API is preferred for structured metadata because it preserves
        type information and supports IPLD linking between objects.

        Returns the CID, or ``None`` on failure.
        """
        try:
            payload = json.dumps(obj, default=str).encode("utf-8")
            client = await self._get_client()
            resp = await client.post(
                "/api/v0/dag/put",
                params={
                    "store-codec": "dag-cbor",
                    "input-codec": "dag-json",
                    "pin": str(pin).lower(),
                },
                files={"file": ("data.json", payload)},
            )
            resp.raise_for_status()
            result = resp.json()
            cid = result.get("Cid", {}).get("/", "")

            self._stats["adds"] += 1
            self.logger.debug("DAG put: %s", cid)
            return cid

        except Exception as exc:
            self._stats["failures"] += 1
            self.logger.warning("IPFS dag/put failed: %s", exc)
            return None

    async def dag_get(self, cid: str) -> dict | None:
        """Retrieve a DAG node by CID.

        Returns the decoded object, or ``None`` on failure.
        """
        try:
            client = await self._get_client()
            resp = await client.post(
                "/api/v0/dag/get", params={"arg": cid},
            )
            resp.raise_for_status()
            return resp.json()

        except Exception as exc:
            self._stats["failures"] += 1
            self.logger.warning("IPFS dag/get failed for %s: %s", cid, exc)
            return None

    # ------------------------------------------------------------------
    # Stats / lifecycle
    # ------------------------------------------------------------------

    def get_stats(self) -> dict:
        """Return cumulative client-side statistics."""
        return {
            **self._stats,
            "available": self._available,
            "bytes_stored_mb": round(self._stats["bytes_stored"] / 1e6, 2),
        }

    async def close(self) -> None:
        """Shut down the HTTP client cleanly."""
        if self._client and not self._client.is_closed:
            await self._client.aclose()
            self._client = None


# ---------------------------------------------------------------------------
# Singleton accessor
# ---------------------------------------------------------------------------

_client: IPFSClient | None = None


def get_ipfs_client() -> IPFSClient:
    """Return the module-level IPFSClient singleton.

    The singleton is created on first call using environment defaults.
    """
    global _client
    if _client is None:
        _client = IPFSClient()
    return _client

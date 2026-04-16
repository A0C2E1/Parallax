"""Cluster health monitoring service.

Runs on nexus-admin as a background task within the API service.
Periodically checks:
- Node reachability (TCP connect to SSH port)
- Service health (HTTP, TCP, Redis protocol)
- Database connectivity
- Redis connectivity
- NFS mount availability
- Inference service latency
- Sweep runner last sweep time

Reports status to:
- /api/v1/health/cluster endpoint
- SensorNode table in database
- Logs (summary every check interval)
"""

import asyncio
import logging
import os
from datetime import datetime, timezone

import httpx


class ClusterMonitor:
    """Monitors health of all cluster components."""

    # Node definitions with expected services and check ports
    NODES = {
        "nexus-master": {
            "ip": "10.0.20.3",
            "wg_ip": "10.42.0.1",
            "services": ["postgres", "redis", "ingestion"],
            "ports": {"postgres": 5432, "redis": 6379, "ingestion_ctrl": 5006},
        },
        "nexus-ai": {
            "ip": "10.0.20.4",
            "wg_ip": "10.42.0.2",
            "services": ["inference"],
            "ports": {"inference": 8501},
        },
        "nexus-ai2": {
            "ip": "10.0.20.6",
            "wg_ip": "10.42.0.3",
            "services": ["ollama"],
            "ports": {},
        },
        "nexus-storage": {
            "ip": "10.0.20.11",
            "wg_ip": "10.42.0.4",
            "services": ["nfs"],
            "ports": {"nfs": 2049},
        },
        "nexus-admin": {
            "ip": "10.0.20.5",
            "wg_ip": "10.42.0.5",
            "services": ["api", "frontend", "sources"],
            "ports": {"api": 8768, "frontend": 80},
        },
    }

    CHECK_INTERVAL_SECONDS = 30
    STALE_THRESHOLD_SECONDS = 120
    CRITICAL_THRESHOLD_SECONDS = 300

    def __init__(self):
        self.logger = logging.getLogger("cluster_monitor")
        self._status: dict = {}
        self._running = True
        self._client: httpx.AsyncClient | None = None

    async def start(self):
        """Start the monitoring loop."""
        self._client = httpx.AsyncClient(timeout=5.0)
        self.logger.info("Cluster monitor started (interval=%ds)", self.CHECK_INTERVAL_SECONDS)

        while self._running:
            try:
                await self._check_all()
            except Exception as e:
                self.logger.error(f"Monitor check failed: {e}")

            await asyncio.sleep(self.CHECK_INTERVAL_SECONDS)

        if self._client:
            await self._client.aclose()

    async def _check_all(self):
        """Run all health checks concurrently."""
        now = datetime.now(timezone.utc)
        results = {}

        # Check all nodes in parallel
        tasks = {
            name: self._check_node(name, info, now)
            for name, info in self.NODES.items()
        }
        node_results = await asyncio.gather(*tasks.values(), return_exceptions=True)
        for name, result in zip(tasks.keys(), node_results):
            if isinstance(result, Exception):
                results[name] = {
                    "node": name, "health": "offline", "timestamp": now.isoformat(),
                    "reachable": False, "services": {}, "error": str(result),
                }
            else:
                results[name] = result

        # System-level checks (run in parallel)
        db_ok, redis_ok, nfs_ok, last_sweep = await asyncio.gather(
            self._check_db(),
            self._check_redis(),
            asyncio.to_thread(self._check_nfs_mount),
            self._get_last_sweep_time(),
        )

        results["_system"] = {
            "db_connection": db_ok,
            "redis_connection": redis_ok,
            "nfs_mounted": nfs_ok,
            "last_sweep": last_sweep,
            "timestamp": now.isoformat(),
        }

        self._status = results

        # Update database
        await self._update_db_node_health(results)

        # Log summary
        online = sum(
            1 for k, v in results.items()
            if not k.startswith("_") and v.get("health") == "online"
        )
        total = len(self.NODES)
        self.logger.debug(f"Health check: {online}/{total} nodes online")

    async def _check_node(self, name: str, info: dict, now: datetime) -> dict:
        """Check a single node's reachability and services."""
        node_status = {
            "node": name,
            "ip": info["ip"],
            "timestamp": now.isoformat(),
            "reachable": False,
            "services": {},
        }

        # Reachability check (SSH port)
        node_status["reachable"] = await self._check_reachable(info["ip"])

        if not node_status["reachable"]:
            node_status["health"] = "offline"
            return node_status

        # Service checks (parallel per node)
        service_tasks = {
            svc: self._check_service(info["ip"], port, svc)
            for svc, port in info.get("ports", {}).items()
        }
        if service_tasks:
            service_results = await asyncio.gather(*service_tasks.values(), return_exceptions=True)
            for svc, result in zip(service_tasks.keys(), service_results):
                if isinstance(result, Exception):
                    node_status["services"][svc] = {"healthy": False, "error": str(result)[:100]}
                else:
                    node_status["services"][svc] = result

        # Determine overall health
        services = node_status["services"]
        if not services:
            node_status["health"] = "online"  # No services to check, but reachable
        elif all(s.get("healthy", False) for s in services.values()):
            node_status["health"] = "online"
        else:
            node_status["health"] = "degraded"

        return node_status

    async def _check_reachable(self, ip: str) -> bool:
        """Check if a node is reachable via TCP connect to SSH port."""
        try:
            _, writer = await asyncio.wait_for(
                asyncio.open_connection(ip, 22), timeout=3.0
            )
            writer.close()
            await writer.wait_closed()
            return True
        except (asyncio.TimeoutError, OSError):
            return False

    async def _check_service(self, ip: str, port: int, service: str) -> dict:
        """Check if a specific service is responding."""
        result = {"port": port, "healthy": False, "latency_ms": None}

        try:
            start = asyncio.get_event_loop().time()

            if service in ("api", "inference"):
                resp = await self._client.get(f"http://{ip}:{port}/health")
                result["healthy"] = resp.status_code == 200
            elif service == "frontend":
                resp = await self._client.get(f"http://{ip}:{port}/nginx-health")
                result["healthy"] = resp.status_code == 200
            elif service == "redis":
                import redis.asyncio as aioredis
                r = aioredis.from_url(f"redis://{ip}:{port}")
                await r.ping()
                await r.aclose()
                result["healthy"] = True
            elif service == "ingestion_ctrl":
                reader, writer = await asyncio.wait_for(
                    asyncio.open_connection(ip, port), timeout=3.0
                )
                writer.write(b"health\n")
                await writer.drain()
                data = await asyncio.wait_for(reader.read(256), timeout=3.0)
                writer.close()
                await writer.wait_closed()
                result["healthy"] = b"OK" in data
            else:
                # Generic TCP connect (postgres, nfs, etc.)
                _, writer = await asyncio.wait_for(
                    asyncio.open_connection(ip, port), timeout=3.0
                )
                writer.close()
                await writer.wait_closed()
                result["healthy"] = True

            latency = (asyncio.get_event_loop().time() - start) * 1000
            result["latency_ms"] = round(latency, 1)

        except Exception as e:
            result["error"] = str(e)[:100]

        return result

    async def _check_db(self) -> bool:
        """Check database connectivity."""
        try:
            from services.db.engine import async_session_factory
            async with async_session_factory() as session:
                from sqlalchemy import text
                await session.execute(text("SELECT 1"))
            return True
        except Exception:
            return False

    async def _check_redis(self) -> bool:
        """Check Redis connectivity."""
        try:
            import redis.asyncio as aioredis
            url = os.environ.get("REDIS_URL", "redis://10.0.20.3:6379/0")
            r = aioredis.from_url(url)
            await r.ping()
            await r.aclose()
            return True
        except Exception:
            return False

    def _check_nfs_mount(self) -> bool:
        """Check if NFS volumes are mounted."""
        return os.path.ismount("/mnt/nfs/raw") or os.path.ismount("/mnt/nexus-nas")

    async def _get_last_sweep_time(self) -> str | None:
        """Get the timestamp of the most recent completed sweep."""
        try:
            from services.db.engine import async_session_factory
            from services.db.repository import get_recent_sweeps
            async with async_session_factory() as session:
                sweeps = await get_recent_sweeps(session, limit=1)
                if sweeps and sweeps[0].completed_at:
                    return sweeps[0].completed_at.isoformat()
        except Exception:
            pass
        return None

    async def _update_db_node_health(self, results: dict):
        """Update SensorNode table with current health status."""
        try:
            from services.db.engine import async_session_factory
            from services.db.repository import upsert_sensor_node, update_node_heartbeat
            async with async_session_factory() as session:
                for node_name, status in results.items():
                    if node_name.startswith("_"):
                        continue
                    node_info = self.NODES.get(node_name, {})
                    await upsert_sensor_node(
                        session,
                        node_id=node_name,
                        device_type="pi5",
                        hostname=node_name,
                        role=node_info.get("services", []),
                    )
                    if status.get("health") == "online":
                        await update_node_heartbeat(session, node_name)
                await session.commit()
        except Exception as e:
            self.logger.debug(f"DB health update failed: {e}")

    def get_status(self) -> dict:
        """Return current cluster status for the API."""
        return self._status

    def stop(self):
        """Signal the monitor to stop."""
        self._running = False


# ---------------------------------------------------------------------------
# Singleton accessor for integration with FastAPI
# ---------------------------------------------------------------------------

_monitor: ClusterMonitor | None = None


def get_monitor() -> ClusterMonitor:
    """Get or create the singleton ClusterMonitor instance."""
    global _monitor
    if _monitor is None:
        _monitor = ClusterMonitor()
    return _monitor

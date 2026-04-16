"""CSI Real-Time Scoring Pipeline.

Subscribes to the Redis ``observations:wifi_csi`` pub/sub channel,
scores each observation through the three-tier CSI scorer, persists
Candidate Events when thresholds are exceeded, and publishes scores
on ``csi:scores`` for the dashboard.

Runs as a background ``asyncio.Task`` within the API service or as a
standalone process on nexus-ai.
"""

from __future__ import annotations

import asyncio
import json
import logging
import os
from datetime import datetime, timezone

import redis.asyncio as aioredis

from services.db.engine import async_session_factory
from services.db.repository import insert_candidate_event
from services.inference.csi_scorer import CSIScorer
from services.shared.schemas import ObservationRead, SourceType

logger = logging.getLogger("csi_pipeline")


class CSIPipeline:
    """Consume CSI observations from Redis and score in real-time."""

    def __init__(
        self,
        redis_url: str | None = None,
        models_dir: str = "models/csi",
        version: str = "v0.1",
    ) -> None:
        self.redis_url = redis_url or os.environ.get(
            "REDIS_URL", "redis://10.0.20.3:6379/0"
        )
        self.scorer = CSIScorer(models_dir=models_dir, version=version)
        self._running = True
        self._stats = {"scored": 0, "events_generated": 0, "errors": 0}
        self._latest: dict[str, dict] = {}  # node_id → latest scores

    # ------------------------------------------------------------------
    # Lifecycle
    # ------------------------------------------------------------------

    async def start(self) -> None:
        """Subscribe to CSI observations and score each one."""
        self.scorer.load_models()

        redis = aioredis.from_url(self.redis_url, decode_responses=False)
        pubsub = redis.pubsub()
        await pubsub.subscribe("observations:wifi_csi")
        logger.info("CSI pipeline started — subscribed to observations:wifi_csi")

        async for message in pubsub.listen():
            if not self._running:
                break
            if message["type"] != "message":
                continue

            try:
                data = json.loads(message["data"])
                obs = _parse_csi_observation(data)
                if obs is None:
                    continue

                # Score across all tiers
                scores = self.scorer.score_observation(obs)
                self._stats["scored"] += 1

                node_id = scores.get("node_id", "unknown")
                self._latest[node_id] = {
                    **scores,
                    "timestamp": datetime.now(timezone.utc).isoformat(),
                }

                # Update the CSI router's in-memory cache
                try:
                    from services.api.routers.csi import update_node_status
                    update_node_status(node_id, scores)
                except Exception:
                    pass

                # Persist events when thresholds exceeded
                events = self.scorer.score_to_events(obs, scores)
                if events:
                    async with async_session_factory() as session:
                        for event in events:
                            await insert_candidate_event(session, event)
                        await session.commit()
                    self._stats["events_generated"] += len(events)

                # Publish scores for dashboard WebSocket
                await redis.publish(
                    "csi:scores",
                    json.dumps(
                        {"node_id": node_id, "scores": scores}, default=str
                    ),
                )

            except asyncio.CancelledError:
                break
            except Exception as exc:
                self._stats["errors"] += 1
                logger.debug("CSI scoring error: %s", exc)

            if self._stats["scored"] % 100 == 0 and self._stats["scored"] > 0:
                logger.info("CSI pipeline: %s", self._stats)

        await pubsub.unsubscribe("observations:wifi_csi")
        logger.info("CSI pipeline stopped")

    def stop(self) -> None:
        self._running = False

    # ------------------------------------------------------------------
    # Queries (for the API)
    # ------------------------------------------------------------------

    def get_latest_scores(self) -> dict:
        """Return the most recent scores for each node."""
        return dict(self._latest)

    def get_stats(self) -> dict:
        return dict(self._stats)


# ======================================================================
# Helper
# ======================================================================


def _parse_csi_observation(data: dict) -> ObservationRead | None:
    """Best-effort parse of a Redis CSI message."""
    try:
        ts_raw = data.get("timestamp_start")
        ts = (
            datetime.fromisoformat(ts_raw)
            if isinstance(ts_raw, str)
            else datetime.now(timezone.utc)
        )

        return ObservationRead(
            observation_id=data.get(
                "observation_id", "00000000-0000-0000-0000-000000000000"
            ),
            source_type=SourceType.WIFI_CSI,
            source_name=data.get("source_name", "esp32_csi"),
            timestamp_start=ts,
            lat=data.get("lat"),
            lon=data.get("lon"),
            signal_summary=data.get("signal_summary", {}),
            confidence_raw=data.get("confidence_raw", 0.7),
            ingested_at=datetime.now(timezone.utc),
        )
    except Exception:
        return None

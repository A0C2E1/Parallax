"""Redis queue consumer for live sensor observations.

The Rust ingestion service and Flipper bridge publish observations to
Redis queues:

* ``observations:queue:wifi_csi``
* ``observations:queue:rf_flipper``

This consumer reads from those queues (via ``BRPOP``), buffers them,
and bulk-inserts into PostgreSQL on a configurable batch/time schedule.
It also forwards every incoming observation to registered WebSocket
broadcast callbacks so the dashboard receives data in real time.

Lifecycle: started as a background ``asyncio.Task`` from the FastAPI
lifespan handler and cancelled on shutdown.
"""

from __future__ import annotations

import asyncio
import json
import logging
import os
from datetime import datetime, timezone

import redis.asyncio as aioredis

from services.db.engine import async_session_factory
from services.db.repository import insert_observations_batch
from services.shared.schemas import ObservationCreate, SourceType

logger = logging.getLogger("redis_consumer")


class RedisObservationConsumer:
    """Consume observations from Redis queues and persist to PostgreSQL."""

    QUEUE_KEYS = [
        "observations:queue:wifi_csi",
        "observations:queue:rf_flipper",
    ]

    def __init__(
        self,
        redis_url: str | None = None,
        batch_size: int = 50,
        flush_interval_s: float = 2.0,
    ) -> None:
        self.redis_url = redis_url or os.environ.get(
            "REDIS_URL", "redis://10.0.20.3:6379/0"
        )
        self.batch_size = batch_size
        self.flush_interval = flush_interval_s

        self._running = True
        self._redis: aioredis.Redis | None = None
        self._buffer: list[ObservationCreate] = []
        self._ws_callbacks: list = []
        self._stats = {"consumed": 0, "persisted": 0, "errors": 0}

    # ------------------------------------------------------------------
    # Lifecycle
    # ------------------------------------------------------------------

    async def start(self) -> None:
        """Connect to Redis and start consuming (blocks until stopped)."""
        self._redis = aioredis.from_url(self.redis_url, decode_responses=False)
        logger.info("Redis consumer started — queues: %s", self.QUEUE_KEYS)

        await asyncio.gather(
            self._consume_loop(),
            self._flush_loop(),
        )

    def stop(self) -> None:
        self._running = False

    # ------------------------------------------------------------------
    # Queue consumption
    # ------------------------------------------------------------------

    async def _consume_loop(self) -> None:
        """``BRPOP`` observations from Redis queues."""
        while self._running:
            try:
                result = await self._redis.brpop(self.QUEUE_KEYS, timeout=1)
                if result is None:
                    continue

                queue_key_raw, raw_data = result
                queue_key = (
                    queue_key_raw.decode()
                    if isinstance(queue_key_raw, bytes)
                    else str(queue_key_raw)
                )

                try:
                    data = json.loads(raw_data)
                except (json.JSONDecodeError, TypeError) as exc:
                    logger.debug("Invalid JSON from Redis: %s", exc)
                    self._stats["errors"] += 1
                    continue

                obs = _parse_observation(data, queue_key)
                if obs is None:
                    continue

                self._buffer.append(obs)
                self._stats["consumed"] += 1

                # Forward to WebSocket subscribers
                for cb in self._ws_callbacks:
                    try:
                        await cb(obs)
                    except Exception:
                        pass

                if len(self._buffer) >= self.batch_size:
                    await self._flush()

            except aioredis.ConnectionError:
                logger.warning("Redis connection lost — retry in 2 s")
                await asyncio.sleep(2)
            except asyncio.CancelledError:
                break
            except Exception as exc:
                logger.error("Consumer error: %s", exc)
                await asyncio.sleep(1)

        # Final flush on shutdown
        await self._flush()

    # ------------------------------------------------------------------
    # Periodic flush
    # ------------------------------------------------------------------

    async def _flush_loop(self) -> None:
        """Flush the buffer every ``flush_interval`` seconds."""
        while self._running:
            try:
                await asyncio.sleep(self.flush_interval)
                await self._flush()
            except asyncio.CancelledError:
                break

    async def _flush(self) -> None:
        """Persist buffered observations to PostgreSQL."""
        if not self._buffer:
            return

        batch = self._buffer[:]
        self._buffer.clear()

        try:
            async with async_session_factory() as session:
                ids = await insert_observations_batch(session, batch)
                await session.commit()
                self._stats["persisted"] += len(ids)
                logger.debug("Flushed %d observations", len(ids))
        except Exception as exc:
            logger.error("DB flush failed (%d obs): %s", len(batch), exc)
            self._stats["errors"] += len(batch)
            # Limited retry: re-queue up to 100 observations
            self._buffer.extend(batch[:100])

    # ------------------------------------------------------------------
    # WebSocket integration
    # ------------------------------------------------------------------

    def register_ws_callback(self, callback) -> None:
        """Register an async callback for real-time WebSocket broadcast."""
        self._ws_callbacks.append(callback)

    def unregister_ws_callback(self, callback) -> None:
        try:
            self._ws_callbacks.remove(callback)
        except ValueError:
            pass

    # ------------------------------------------------------------------
    # Stats
    # ------------------------------------------------------------------

    def get_stats(self) -> dict:
        return dict(self._stats)


# ======================================================================
# Module-level singleton
# ======================================================================

_consumer: RedisObservationConsumer | None = None


def get_consumer() -> RedisObservationConsumer:
    """Return the module-level consumer singleton."""
    global _consumer
    if _consumer is None:
        _consumer = RedisObservationConsumer()
    return _consumer


# ======================================================================
# Parsing helper
# ======================================================================


def _parse_observation(
    data: dict, queue_key: str
) -> ObservationCreate | None:
    """Convert a Redis JSON payload into an ``ObservationCreate``."""
    try:
        if "wifi_csi" in queue_key:
            source_type = SourceType.WIFI_CSI
        elif "rf_flipper" in queue_key:
            source_type = SourceType.RF_FLIPPER
        else:
            source_type = SourceType.API_EXTERNAL

        ts_raw = data.get("timestamp_start")
        if ts_raw:
            ts = (
                datetime.fromisoformat(ts_raw)
                if isinstance(ts_raw, str)
                else datetime.now(timezone.utc)
            )
        else:
            ts = datetime.now(timezone.utc)

        te_raw = data.get("timestamp_end")
        ts_end = (
            datetime.fromisoformat(te_raw)
            if te_raw and isinstance(te_raw, str)
            else None
        )

        return ObservationCreate(
            source_type=source_type,
            source_name=data.get("source_name", f"live_{source_type.value}"),
            timestamp_start=ts,
            timestamp_end=ts_end,
            lat=data.get("lat"),
            lon=data.get("lon"),
            altitude_m=data.get("altitude_m"),
            signal_summary=data.get("signal_summary"),
            confidence_raw=data.get("confidence_raw"),
            metadata=data.get("metadata"),
        )
    except Exception as exc:
        logger.debug("Observation parse error: %s", exc)
        return None

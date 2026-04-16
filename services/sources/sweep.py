"""Sweep orchestrator — runs all source modules in parallel.

Implements the Crucix pattern: each source is independent, failures are
isolated and logged, and the sweep completes even if individual sources
fail. This is the primary ingestion entry point.
"""

from __future__ import annotations

import asyncio
import logging
import uuid
from datetime import datetime, timezone

from services.shared.schemas import ObservationCreate, SweepResult
from services.sources.base import BaseSource

logger = logging.getLogger(__name__)


class SweepOrchestrator:
    """Runs all registered source modules concurrently and collects results."""

    def __init__(self, sources: list[BaseSource] | None = None):
        self._sources: dict[str, BaseSource] = {}
        for source in sources or []:
            self.register(source)

    def register(self, source: BaseSource) -> None:
        """Add a source module to the sweep roster."""
        self._sources[source.source_name] = source
        logger.info("Registered source: %s (%s)", source.source_name, source.source_type.value)

    def deregister(self, source_name: str) -> BaseSource | None:
        """Remove a source module by name. Returns the removed source or None."""
        removed = self._sources.pop(source_name, None)
        if removed:
            logger.info("Deregistered source: %s", source_name)
        return removed

    @property
    def sources(self) -> list[BaseSource]:
        return list(self._sources.values())

    async def run_sweep(self) -> SweepResult:
        """Execute a full sweep across all registered sources.

        Each source runs concurrently. Failures are caught per-source so one
        broken feed never aborts the entire sweep.
        """
        sweep_id = f"sweep-{datetime.now(timezone.utc).strftime('%Y%m%dT%H%M%SZ')}-{uuid.uuid4().hex[:8]}"
        started_at = datetime.now(timezone.utc)
        sources_queried = [s.source_name for s in self._sources.values()]

        logger.info("Starting sweep %s with %d sources: %s", sweep_id, len(sources_queried), sources_queried)

        results = await asyncio.gather(
            *(self._fetch_source(source, sweep_id) for source in self._sources.values()),
            return_exceptions=True,
        )

        all_observations: list[ObservationCreate] = []
        succeeded: list[str] = []
        failed: list[str] = []

        for source, result in zip(self._sources.values(), results):
            if isinstance(result, BaseException):
                failed.append(source.source_name)
                logger.error(
                    "Source %s failed during sweep %s: %s",
                    source.source_name, sweep_id, result,
                    exc_info=result,
                )
            else:
                succeeded.append(source.source_name)
                all_observations.extend(result)
                logger.info(
                    "Source %s returned %d observations in sweep %s",
                    source.source_name, len(result), sweep_id,
                )

        completed_at = datetime.now(timezone.utc)

        sweep_result = SweepResult(
            sweep_id=sweep_id,
            started_at=started_at,
            completed_at=completed_at,
            sources_queried=sources_queried,
            sources_succeeded=succeeded,
            sources_failed=failed,
            observation_count=len(all_observations),
            observations=all_observations,
        )

        logger.info(
            "Sweep %s complete: %d observations, %d/%d sources succeeded",
            sweep_id, len(all_observations), len(succeeded), len(sources_queried),
        )

        return sweep_result

    async def _fetch_source(
        self, source: BaseSource, sweep_id: str
    ) -> list[ObservationCreate]:
        """Fetch from a single source, injecting the sweep_id into each observation."""
        observations = await source.fetch()
        for obs in observations:
            obs.sweep_id = sweep_id
        return observations

    async def close_all(self) -> None:
        """Shut down all source HTTP clients."""
        for source in self._sources.values():
            await source.close()

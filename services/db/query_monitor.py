"""Database query performance monitoring.

Logs slow queries, tracks per-path query statistics, and provides metrics
for optimization. Integrates with the health API for dashboard visibility.

Usage:
    from services.db.query_monitor import timed_query

    async def get_observations(session, ...):
        with timed_query("get_observations"):
            result = await session.execute(...)
            return result
"""

import logging
import time
from dataclasses import dataclass
from datetime import datetime, timezone


@dataclass
class QueryStats:
    """Aggregate statistics for a single query path."""
    path: str
    count: int = 0
    total_ms: float = 0
    max_ms: float = 0
    min_ms: float = float('inf')
    slow_count: int = 0

    @property
    def avg_ms(self) -> float:
        return self.total_ms / self.count if self.count > 0 else 0


class QueryMonitor:
    """Tracks query performance across the application."""

    SLOW_THRESHOLD_MS = 500  # Log queries slower than this

    def __init__(self):
        self.logger = logging.getLogger("query_monitor")
        self._stats: dict[str, QueryStats] = {}
        self._slow_queries: list[dict] = []
        self._max_slow_log = 100

    def record(self, query_path: str, duration_ms: float, query_text: str = ""):
        """Record a query execution with timing."""
        if query_path not in self._stats:
            self._stats[query_path] = QueryStats(path=query_path)

        stats = self._stats[query_path]
        stats.count += 1
        stats.total_ms += duration_ms
        stats.max_ms = max(stats.max_ms, duration_ms)
        stats.min_ms = min(stats.min_ms, duration_ms)

        if duration_ms > self.SLOW_THRESHOLD_MS:
            stats.slow_count += 1
            self.logger.warning(
                "SLOW QUERY (%.0fms): %s", duration_ms, query_path,
            )
            self._slow_queries.append({
                "path": query_path,
                "duration_ms": round(duration_ms, 1),
                "timestamp": datetime.now(timezone.utc).isoformat(),
                "query_preview": query_text[:200] if query_text else "",
            })
            if len(self._slow_queries) > self._max_slow_log:
                self._slow_queries = self._slow_queries[-self._max_slow_log:]

    def get_stats(self) -> dict:
        """Get all query performance statistics."""
        sorted_stats = sorted(
            self._stats.items(), key=lambda x: -x[1].total_ms,
        )
        return {
            "queries": {
                path: {
                    "count": s.count,
                    "avg_ms": round(s.avg_ms, 1),
                    "max_ms": round(s.max_ms, 1),
                    "min_ms": round(s.min_ms, 1) if s.min_ms != float('inf') else 0,
                    "slow_count": s.slow_count,
                    "total_ms": round(s.total_ms, 0),
                }
                for path, s in sorted_stats
            },
            "slow_queries": self._slow_queries[-20:],
            "total_queries": sum(s.count for s in self._stats.values()),
            "total_slow": sum(s.slow_count for s in self._stats.values()),
        }

    def reset(self):
        """Reset all statistics."""
        self._stats.clear()
        self._slow_queries.clear()


# ---------------------------------------------------------------------------
# Singleton
# ---------------------------------------------------------------------------

_monitor = QueryMonitor()


def get_query_monitor() -> QueryMonitor:
    """Get the singleton QueryMonitor instance."""
    return _monitor


# ---------------------------------------------------------------------------
# Context manager for timing queries
# ---------------------------------------------------------------------------

class timed_query:
    """Context manager that records query execution time.

    Usage:
        with timed_query("get_observations"):
            result = await session.execute(stmt)
    """

    def __init__(self, path: str, query_text: str = ""):
        self.path = path
        self.query_text = query_text
        self.start = 0.0
        self.duration_ms = 0.0

    def __enter__(self):
        self.start = time.monotonic()
        return self

    def __exit__(self, *args):
        self.duration_ms = (time.monotonic() - self.start) * 1000
        get_query_monitor().record(self.path, self.duration_ms, self.query_text)

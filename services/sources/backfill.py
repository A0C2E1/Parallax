"""Source data backfill system.

Detects gaps in observation data (periods where a source should have produced
data but didn't) and schedules recovery fetches to fill them.

Gap detection:
- Compare expected sweep interval against actual observation timestamps
- Flag gaps > 2x the expected sweep interval
- Track gap history for each source

Recovery:
- For API sources: re-fetch with time range covering the gap
- For historical sources: re-run ETL for the gap period
- For live sensors: log the gap (cannot recover real-time data)
"""

from __future__ import annotations

import logging
from dataclasses import dataclass
from datetime import datetime, timedelta, timezone


@dataclass
class DataGap:
    """A detected gap in observation data for a source."""

    source_type: str
    gap_start: datetime
    gap_end: datetime
    expected_observations: int
    actual_observations: int = 0
    recovered: bool = False
    recovery_attempted: bool = False
    recovery_error: str = ""

    @property
    def duration(self) -> timedelta:
        return self.gap_end - self.gap_start

    @property
    def duration_hours(self) -> float:
        return self.duration.total_seconds() / 3600


# Sources that support backfill (can re-fetch historical windows)
BACKFILLABLE_SOURCES = frozenset({
    "api_acled", "api_gdelt", "api_firms", "iss_ephemeris",
    "api_radiation", "api_noaa",
})

# Sources that are real-time only (gaps cannot be recovered)
REALTIME_ONLY_SOURCES = frozenset({
    "api_adsb", "api_ais", "wifi_csi", "rf_flipper",
    "sdr_hackrf", "sdr_kraken",
})


class BackfillManager:
    """Detects data gaps and manages recovery."""

    MAX_GAP_HISTORY = 500  # Keep at most N gap records

    def __init__(self, expected_interval_seconds: int = 900):
        self.expected_interval = timedelta(seconds=expected_interval_seconds)
        self.gap_threshold = self.expected_interval * 2
        self.logger = logging.getLogger("backfill")
        self._gaps: list[DataGap] = []
        self._last_observation: dict[str, datetime] = {}

    def check_for_gaps(
        self,
        source_type: str,
        latest_observation_time: datetime | None,
    ):
        """Check if there's a gap since the last observation from this source.

        Call after each sweep with the most recent observation timestamp.
        """
        if latest_observation_time is None:
            return

        # Ensure timezone-aware
        if latest_observation_time.tzinfo is None:
            latest_observation_time = latest_observation_time.replace(tzinfo=timezone.utc)

        last_known = self._last_observation.get(source_type)

        if last_known:
            gap_duration = latest_observation_time - last_known
            if gap_duration > self.gap_threshold:
                gap = DataGap(
                    source_type=source_type,
                    gap_start=last_known,
                    gap_end=latest_observation_time,
                    expected_observations=max(1, int(gap_duration / self.expected_interval)),
                )
                self._gaps.append(gap)

                # Prune old gaps
                if len(self._gaps) > self.MAX_GAP_HISTORY:
                    self._gaps = self._gaps[-self.MAX_GAP_HISTORY:]

                if source_type in BACKFILLABLE_SOURCES:
                    self.logger.warning(
                        "Data gap: %s missing %.1fh (%s to %s) — backfill available",
                        source_type, gap.duration_hours,
                        last_known.isoformat()[:19], latest_observation_time.isoformat()[:19],
                    )
                elif source_type in REALTIME_ONLY_SOURCES:
                    self.logger.info(
                        "Data gap: %s missing %.1fh (real-time only, cannot backfill)",
                        source_type, gap.duration_hours,
                    )
                else:
                    self.logger.warning(
                        "Data gap: %s missing %.1fh",
                        source_type, gap.duration_hours,
                    )

        self._last_observation[source_type] = latest_observation_time

    def get_pending_backfills(self) -> list[DataGap]:
        """Get gaps eligible for recovery (backfillable, not yet attempted)."""
        return [
            g for g in self._gaps
            if not g.recovered
            and not g.recovery_attempted
            and g.source_type in BACKFILLABLE_SOURCES
        ]

    async def execute_backfill(self, gap: DataGap, source_module) -> int:
        """Execute a backfill fetch for a specific gap.

        Configures the source module to fetch the gap period, executes
        the fetch, and records the result.

        Returns: number of observations recovered.
        """
        self.logger.info(
            "Backfilling %s: %s to %s (%.1fh)",
            gap.source_type,
            gap.gap_start.isoformat()[:19],
            gap.gap_end.isoformat()[:19],
            gap.duration_hours,
        )

        gap.recovery_attempted = True

        try:
            # Save and override source config for the gap period
            original_config = dict(source_module.config) if source_module.config else {}

            if hasattr(source_module, '_last_fetch'):
                source_module._last_fetch = gap.gap_start

            days_needed = max(1, int(gap.duration_hours / 24) + 1)
            if 'days_lookback' in original_config or hasattr(source_module, 'days_lookback'):
                source_module.config["days_lookback"] = days_needed

            observations = await source_module.fetch()

            # Restore original config
            source_module.config.update(original_config)

            gap.actual_observations = len(observations)
            gap.recovered = len(observations) > 0

            self.logger.info(
                "Backfill %s: %d observations recovered",
                gap.source_type, len(observations),
            )
            return len(observations)

        except Exception as exc:
            gap.recovery_error = str(exc)[:200]
            self.logger.error("Backfill failed for %s: %s", gap.source_type, exc)
            return 0

    def get_gaps_for_source(self, source_type: str) -> list[DataGap]:
        """Get all gaps for a specific source."""
        return [g for g in self._gaps if g.source_type == source_type]

    def get_gap_summary(self) -> dict:
        """Summary of all detected gaps and recovery status."""
        pending = self.get_pending_backfills()
        source_counts: dict[str, int] = {}
        for g in self._gaps:
            source_counts[g.source_type] = source_counts.get(g.source_type, 0) + 1

        return {
            "total_gaps": len(self._gaps),
            "pending_backfills": len(pending),
            "recovered": sum(1 for g in self._gaps if g.recovered),
            "failed": sum(
                1 for g in self._gaps if g.recovery_attempted and not g.recovered
            ),
            "unrecoverable": sum(
                1 for g in self._gaps if g.source_type in REALTIME_ONLY_SOURCES
            ),
            "gaps_by_source": source_counts,
            "total_gap_hours": round(
                sum(g.duration_hours for g in self._gaps), 1
            ),
            "pending_details": [
                {
                    "source_type": g.source_type,
                    "gap_start": g.gap_start.isoformat(),
                    "gap_end": g.gap_end.isoformat(),
                    "duration_hours": round(g.duration_hours, 1),
                }
                for g in pending[:20]
            ],
        }


# ---------------------------------------------------------------------------
# Singleton
# ---------------------------------------------------------------------------

_manager: BackfillManager | None = None


def get_backfill_manager() -> BackfillManager:
    """Get or create the singleton BackfillManager."""
    global _manager
    if _manager is None:
        import os
        interval = int(os.environ.get("SWEEP_INTERVAL_SECONDS", "900"))
        _manager = BackfillManager(expected_interval_seconds=interval)
    return _manager

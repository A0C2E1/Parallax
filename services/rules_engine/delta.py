"""Sweep delta computation engine — Crucix pattern.

Instead of evaluating absolute values, we track what *changed* between
consecutive sweeps. A region going from 2 conflict events to 15 in one
cycle is far more significant than a region that always has 15.

The engine produces a :class:`SweepDelta` containing:

* per-source observation count deltas (surge / drop detection)
* spatially-new observations (no match within 10 km in previous sweep)
* regional hotspot analysis on a configurable lat/lon grid
* structured :class:`DeltaRecord` items for each significant change

Usage::

    engine = SweepDeltaEngine(grid_size_deg=2.0)
    delta  = engine.compute_delta(
        current_observations, previous_observations,
        current_sweep_id, previous_sweep_id,
    )
"""

from __future__ import annotations

import logging
from collections import defaultdict
from dataclasses import dataclass, field
from datetime import datetime, timezone

from services.shared.geo_utils import haversine
from services.shared.schemas import ObservationRead


# ======================================================================
# Data types
# ======================================================================


@dataclass
class DeltaRecord:
    """One significant change detected between sweeps."""

    delta_type: str  # "new", "escalated", "de_escalated", "disappeared"
    source_type: str
    description: str
    severity: str  # "high", "medium", "low"
    observations: list[ObservationRead]
    region: str | None = None  # grid-cell key, e.g. "50,30"
    lat: float | None = None
    lon: float | None = None


@dataclass
class SweepDelta:
    """Result of comparing two consecutive sweeps."""

    current_sweep_id: str
    previous_sweep_id: str | None
    computed_at: datetime = field(
        default_factory=lambda: datetime.now(timezone.utc),
    )

    # Summary counts
    new_observations: int = 0
    disappeared_observations: int = 0

    # Per-source deltas
    # {source_type: {"current": N, "previous": N, "delta": N, "pct_change": float}}
    source_deltas: dict[str, dict] = field(default_factory=dict)

    # Significant changes (sorted by severity)
    records: list[DeltaRecord] = field(default_factory=list)

    # Regional activity changes (grid-cell key → delta info)
    region_deltas: dict[str, dict] = field(default_factory=dict)


# ======================================================================
# Engine
# ======================================================================


class SweepDeltaEngine:
    """Computes deltas between consecutive sweeps.

    Args:
        grid_size_deg: Side length of the regional aggregation grid in
            degrees.  2.0° ≈ 220 km at the equator — coarse enough to
            be fast, fine enough to isolate conflict zones.
    """

    def __init__(self, grid_size_deg: float = 2.0) -> None:
        self.grid_size = grid_size_deg
        self.logger = logging.getLogger("sweep_delta")

    # ------------------------------------------------------------------
    # Public API
    # ------------------------------------------------------------------

    def compute_delta(
        self,
        current_observations: list[ObservationRead],
        previous_observations: list[ObservationRead],
        current_sweep_id: str,
        previous_sweep_id: str | None = None,
    ) -> SweepDelta:
        """Compare *current_observations* against *previous_observations*.

        Returns a :class:`SweepDelta` with per-source counts, regional
        hotspot detection, and a list of :class:`DeltaRecord` items for
        every significant change.
        """
        delta = SweepDelta(
            current_sweep_id=current_sweep_id,
            previous_sweep_id=previous_sweep_id,
        )

        # ---- per-source count comparison ----
        curr_by_src = _group_by_source(current_observations)
        prev_by_src = _group_by_source(previous_observations)

        all_sources = set(curr_by_src) | set(prev_by_src)

        for source in all_sources:
            curr_count = len(curr_by_src.get(source, []))
            prev_count = len(prev_by_src.get(source, []))
            change = curr_count - prev_count

            if prev_count > 0:
                pct = change / prev_count * 100
            elif curr_count > 0:
                pct = 100.0
            else:
                pct = 0.0

            delta.source_deltas[source] = {
                "current": curr_count,
                "previous": prev_count,
                "delta": change,
                "pct_change": round(pct, 1),
            }

            # Surge detection
            if prev_count > 0 and pct > 200:
                delta.records.append(
                    DeltaRecord(
                        delta_type="escalated",
                        source_type=source,
                        description=(
                            f"{source} observations surged: "
                            f"{prev_count} → {curr_count} ({pct:+.0f}%)"
                        ),
                        severity="high" if pct > 500 else "medium",
                        observations=curr_by_src.get(source, [])[:5],
                    )
                )

            # Drop detection
            elif prev_count > 5 and change < 0 and abs(pct) > 50:
                delta.records.append(
                    DeltaRecord(
                        delta_type="de_escalated",
                        source_type=source,
                        description=(
                            f"{source} observations dropped: "
                            f"{prev_count} → {curr_count} ({pct:+.0f}%)"
                        ),
                        severity="medium" if abs(pct) > 75 else "low",
                        observations=curr_by_src.get(source, [])[:3],
                    )
                )

        # ---- spatially-new / disappeared observations ----
        delta.new_observations = _count_spatially_new(
            current_observations, previous_observations
        )
        delta.disappeared_observations = _count_spatially_new(
            previous_observations, current_observations
        )

        # ---- regional grid analysis ----
        curr_grid = self._grid_aggregate(current_observations)
        prev_grid = self._grid_aggregate(previous_observations)
        delta.region_deltas = self._compute_regional_deltas(
            curr_grid, prev_grid, delta
        )

        self.logger.info(
            "Delta computed: %d new, %d disappeared, %d change records",
            delta.new_observations,
            delta.disappeared_observations,
            len(delta.records),
        )

        return delta

    # ------------------------------------------------------------------
    # Grid helpers
    # ------------------------------------------------------------------

    def _grid_cell(self, lat: float, lon: float) -> str:
        """Snap lat/lon to the nearest grid-cell key."""
        g = self.grid_size
        grid_lat = int(lat / g) * g
        grid_lon = int(lon / g) * g
        return f"{grid_lat:.0f},{grid_lon:.0f}"

    def _grid_aggregate(
        self, observations: list[ObservationRead]
    ) -> dict[str, dict]:
        """Bin observations into geographic grid cells."""
        grid: dict[str, dict] = defaultdict(
            lambda: {"count": 0, "sources": set(), "obs": []}
        )

        for obs in observations:
            if obs.lat is None or obs.lon is None:
                continue
            cell = self._grid_cell(obs.lat, obs.lon)
            grid[cell]["count"] += 1
            src = (
                obs.source_type
                if isinstance(obs.source_type, str)
                else obs.source_type.value
            )
            grid[cell]["sources"].add(src)
            grid[cell]["obs"].append(obs)

        return dict(grid)

    def _compute_regional_deltas(
        self,
        curr_grid: dict[str, dict],
        prev_grid: dict[str, dict],
        delta: SweepDelta,
    ) -> dict[str, dict]:
        """Compare regional activity and flag emerging hotspots."""
        all_cells = set(curr_grid) | set(prev_grid)
        region_deltas: dict[str, dict] = {}

        for cell in all_cells:
            curr = curr_grid.get(cell, {"count": 0, "sources": set()})
            prev = prev_grid.get(cell, {"count": 0, "sources": set()})

            curr_count = curr["count"]
            prev_count = prev["count"]
            change = curr_count - prev_count

            if abs(change) < 3:
                continue  # ignore noise

            curr_sources = curr.get("sources", set())
            prev_sources = prev.get("sources", set())

            region_deltas[cell] = {
                "current_count": curr_count,
                "previous_count": prev_count,
                "delta": change,
                "current_sources": sorted(curr_sources),
                "new_sources": sorted(curr_sources - prev_sources),
            }

            # Flag emerging hotspots
            is_hotspot = change > 10 or (
                prev_count > 0 and change / prev_count > 2.0
            )
            if not is_hotspot:
                continue

            try:
                lat_str, lon_str = cell.split(",")
                cell_lat = float(lat_str) + self.grid_size / 2
                cell_lon = float(lon_str) + self.grid_size / 2
            except (ValueError, IndexError):
                cell_lat, cell_lon = None, None

            delta.records.append(
                DeltaRecord(
                    delta_type="new" if prev_count == 0 else "escalated",
                    source_type="multi_source",
                    description=(
                        f"Regional activity surge at grid ({cell}): "
                        f"{prev_count} → {curr_count} observations (+{change}). "
                        f"Sources: {', '.join(sorted(curr_sources))}"
                    ),
                    severity="high" if change > 20 else "medium",
                    observations=curr.get("obs", [])[:5],
                    region=cell,
                    lat=cell_lat,
                    lon=cell_lon,
                )
            )

        return region_deltas


# ======================================================================
# Module-level helpers
# ======================================================================


def _group_by_source(
    observations: list[ObservationRead],
) -> dict[str, list[ObservationRead]]:
    groups: dict[str, list] = defaultdict(list)
    for obs in observations:
        src = (
            obs.source_type
            if isinstance(obs.source_type, str)
            else obs.source_type.value
        )
        groups[src].append(obs)
    return dict(groups)


def _count_spatially_new(
    target: list[ObservationRead],
    reference: list[ObservationRead],
    threshold_km: float = 10.0,
) -> int:
    """Count observations in *target* with no close match in *reference*.

    An observation is "new" if no observation in *reference* is within
    *threshold_km* of it.
    """
    if not reference:
        return sum(1 for o in target if o.lat is not None and o.lon is not None)

    # Pre-filter reference to only geo-valid observations
    ref_geo = [(o.lat, o.lon) for o in reference if o.lat is not None and o.lon is not None]
    if not ref_geo:
        return sum(1 for o in target if o.lat is not None and o.lon is not None)

    new_count = 0
    for obs in target:
        if obs.lat is None or obs.lon is None:
            continue

        is_new = True
        for rlat, rlon in ref_geo:
            if haversine(obs.lat, obs.lon, rlat, rlon) < threshold_km:
                is_new = False
                break

        if is_new:
            new_count += 1

    return new_count

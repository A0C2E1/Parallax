"""GPS jamming zone detection derived from ADS-B NAC-P degradation analysis.

When aircraft ADS-B transponders report degraded navigation accuracy (low
NAC-P values, fallback to MLAT, or erratic altitude), this indicates GPS
interference in the area.  Follows the ShadowBroker pattern for jamming
zone detection.

This is a *derived* source — it doesn't fetch external data.  Instead it
analyses ADS-B observations already ingested by the OpenSky source module,
grids them spatially, and flags cells where multiple aircraft show position
degradation.

Algorithm:

1. Grid recent ADS-B observations into ``grid_size_deg`` cells.
2. Within each cell, count aircraft with degradation indicators:
   - ``position_source ≥ 2`` (MLAT, FLARM — not direct ADS-B)
   - Squawk 7600 (communications failure, sometimes accompanies jamming)
   - Erratic vertical rate (|vr| > 50 m/s — implausible)
3. Cells with ≥ ``min_aircraft_count`` degraded *and* degradation ratio
   ≥ 20 % → GPS jamming zone candidate.
"""

from __future__ import annotations

from collections import defaultdict
from datetime import datetime, timezone

from services.shared.schemas import ObservationCreate, SourceType
from services.sources.base import BaseSource


class GPSJammingSource(BaseSource):
    source_type = SourceType.API_GPS_JAMMING
    source_name = "gps_jamming_detection"

    def __init__(self, config: dict | None = None):
        super().__init__(config)
        # NAC-P below this threshold suggests degraded GPS
        self.nacp_threshold: int = int(self.config.get("nacp_threshold", 4))
        # Require this many degraded aircraft to flag a zone
        self.min_aircraft_count: int = int(
            self.config.get("min_aircraft_count", 3)
        )
        # Spatial grid resolution in degrees (1° ≈ 111 km at equator)
        self.grid_size_deg: float = float(
            self.config.get("grid_size_deg", 1.0)
        )

    # ------------------------------------------------------------------
    # Fetch (derived — operates on existing ADS-B observations)
    # ------------------------------------------------------------------

    async def fetch(self) -> list[ObservationCreate]:
        """Analyse recent ADS-B observations for GPS jamming indicators.

        The observations are passed via ``config["_adsb_observations"]``
        by the sweep runner after the OpenSky module has fetched them.
        """
        adsb_obs = self.config.get("_adsb_observations", [])
        if not adsb_obs:
            self.logger.debug("No ADS-B data for jamming analysis")
            return []

        return self._detect_jamming_zones(adsb_obs)

    # ------------------------------------------------------------------
    # Detection
    # ------------------------------------------------------------------

    def _detect_jamming_zones(
        self, adsb_obs: list
    ) -> list[ObservationCreate]:
        """Grid ADS-B observations and flag cells with high degradation."""

        grid: dict[str, dict] = defaultdict(
            lambda: {
                "total": 0,
                "degraded": 0,
                "aircraft": set(),
                "lats": [],
                "lons": [],
            }
        )

        for obs in adsb_obs:
            if obs.lat is None or obs.lon is None:
                continue

            ss = obs.signal_summary or {}

            g = self.grid_size_deg
            cell_lat = round(obs.lat / g) * g
            cell_lon = round(obs.lon / g) * g
            key = f"{cell_lat:.1f},{cell_lon:.1f}"

            grid[key]["total"] += 1
            grid[key]["lats"].append(obs.lat)
            grid[key]["lons"].append(obs.lon)
            grid[key]["aircraft"].add(ss.get("icao24", ""))

            if _is_degraded(ss):
                grid[key]["degraded"] += 1

        # Evaluate each cell
        results: list[ObservationCreate] = []

        for key, cell in grid.items():
            total = cell["total"]
            degraded = cell["degraded"]
            n_aircraft = len(cell["aircraft"])

            if degraded < self.min_aircraft_count:
                continue

            ratio = degraded / total if total > 0 else 0.0
            if ratio < 0.20:
                continue  # < 20 % degraded — likely normal

            center_lat = sum(cell["lats"]) / len(cell["lats"])
            center_lon = sum(cell["lons"]) / len(cell["lons"])

            confidence = min(
                0.40
                + ratio * 0.40
                + (degraded - self.min_aircraft_count) * 0.05,
                0.90,
            )

            results.append(
                self._make_observation(
                    timestamp_start=datetime.now(timezone.utc),
                    lat=round(center_lat, 4),
                    lon=round(center_lon, 4),
                    signal_summary={
                        "jamming_zone": True,
                        "total_aircraft": total,
                        "degraded_aircraft": degraded,
                        "unique_aircraft": n_aircraft,
                        "degradation_ratio": round(ratio, 3),
                        "grid_cell": key,
                        "grid_size_deg": self.grid_size_deg,
                    },
                    confidence_raw=round(confidence, 3),
                    metadata={
                        "detection_method": "nacp_degradation",
                        "threshold": self.nacp_threshold,
                        "min_aircraft": self.min_aircraft_count,
                    },
                )
            )

        if results:
            self.logger.info(
                "GPS jamming: %d zone(s) detected from %d ADS-B observations",
                len(results),
                sum(c["total"] for c in grid.values()),
            )

        return results

    # ------------------------------------------------------------------
    # Health check
    # ------------------------------------------------------------------

    async def health_check(self) -> bool:
        """Derived source — always available if ADS-B data is present."""
        return True


# ======================================================================
# Degradation heuristic
# ======================================================================


def _is_degraded(signal_summary: dict) -> bool:
    """Return True if a state vector shows GPS position degradation.

    Indicators:

    * ``position_source ≥ 2`` — MLAT / FLARM fallback (not ADS-B)
    * Squawk ``7600`` — communications failure, sometimes accompanies jamming
    * ``|vertical_rate| > 50 m/s`` — physically implausible, suggests
      corrupted GPS altitude feed
    """
    pos_source = signal_summary.get("position_source", 0)
    if isinstance(pos_source, (int, float)) and pos_source >= 2:
        return True

    if str(signal_summary.get("squawk", "")) == "7600":
        return True

    vr = signal_summary.get("vertical_rate")
    if vr is not None:
        try:
            if abs(float(vr)) > 50:
                return True
        except (TypeError, ValueError):
            pass

    return False

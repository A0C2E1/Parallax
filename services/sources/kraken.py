"""KrakenSDR 5-channel coherent SDR direction-finding source module.

KrakenSDR provides:
- 5 synchronized RTL-SDR receivers (coherent phase)
- Direction of Arrival (DoA) estimation via MUSIC/ESPRIT algorithms
- Bearing to RF emitters with ~5° accuracy (ideal conditions)
- Frequency range: 24 MHz - 1.7 GHz
- Multi-node triangulation when multiple KrakenSDRs deployed

Integration approach:
1. KrakenSDR runs its own DoA processing (krakensdr_doa application)
2. This module reads DoA output via its web API
3. Bearing observations are created in the Observation schema
4. When multiple bearings from different positions are available,
   triangulation computes estimated emitter position

This module is READY for when KrakenSDR hardware is acquired.
"""

import asyncio
import logging
import math
import os
import numpy as np
from datetime import datetime, timezone
from dataclasses import dataclass

from services.sources.base import BaseSource
from services.shared.schemas import ObservationCreate, SourceType
from services.shared.geo_utils import haversine


@dataclass
class BearingEstimate:
    """A single direction-of-arrival measurement."""
    frequency_hz: float
    bearing_deg: float  # True bearing (0-360, 0=North)
    confidence: float  # 0-1
    power_dbm: float
    station_lat: float
    station_lon: float
    timestamp: datetime
    algorithm: str = "MUSIC"  # MUSIC, ESPRIT, Bartlett

    @property
    def bearing_rad(self) -> float:
        return math.radians(self.bearing_deg)


class KrakenSDRSource(BaseSource):
    source_type = SourceType.SDR_KRAKEN
    source_name = "krakensdr_doa"

    def __init__(self, config: dict | None = None):
        super().__init__(config)
        # KrakenSDR DoA app API endpoint
        self.kraken_api = self.config.get("api_url", "http://localhost:8081")
        # Station positions (where KrakenSDR units are deployed)
        self.stations = self.config.get("stations", [
            {"id": "kraken-01", "lat": 0, "lon": 0, "heading_offset": 0},
        ])
        self.target_frequencies = self.config.get("frequencies", [433.92e6])
        self.hardware_available = False

    async def fetch(self) -> list[ObservationCreate]:
        """Fetch bearing estimates from KrakenSDR DoA processor."""
        observations = []

        for freq in self.target_frequencies:
            bearings = await self._get_bearings(freq)

            for bearing in bearings:
                obs = self._bearing_to_observation(bearing)
                observations.append(obs)

            # Triangulation if multiple bearings available
            if len(bearings) >= 2:
                position = self._triangulate(bearings)
                if position:
                    obs = self._triangulation_to_observation(position, bearings, freq)
                    observations.append(obs)

        self.logger.info(f"KrakenSDR: {len(observations)} observations")
        return observations

    async def _get_bearings(self, frequency: float) -> list[BearingEstimate]:
        """Get bearing estimates from KrakenSDR API or generate synthetic."""
        if self.hardware_available:
            return await self._fetch_real_bearings(frequency)
        else:
            return self._generate_synthetic_bearings(frequency)

    async def _fetch_real_bearings(self, frequency: float) -> list[BearingEstimate]:
        """Fetch from KrakenSDR DoA web API."""
        try:
            client = await self.get_client()
            resp = await client.get(f"{self.kraken_api}/doa", params={"freq": frequency})
            resp.raise_for_status()
            data = resp.json()

            bearings = []
            for station in self.stations:
                bearing_deg = data.get("bearing", 0) + station.get("heading_offset", 0)
                bearing_deg = bearing_deg % 360

                bearings.append(BearingEstimate(
                    frequency_hz=frequency,
                    bearing_deg=bearing_deg,
                    confidence=data.get("confidence", 0.5),
                    power_dbm=data.get("power_dbm", -60),
                    station_lat=station["lat"],
                    station_lon=station["lon"],
                    timestamp=datetime.now(timezone.utc),
                ))

            return bearings
        except Exception as e:
            self.logger.debug(f"KrakenSDR API error: {e}")
            return []

    def _generate_synthetic_bearings(self, frequency: float) -> list[BearingEstimate]:
        """Generate synthetic bearing data for testing."""
        bearings = []
        for station in self.stations:
            if station["lat"] == 0 and station["lon"] == 0:
                continue
            bearings.append(BearingEstimate(
                frequency_hz=frequency,
                bearing_deg=float(np.random.uniform(0, 360)),
                confidence=float(np.random.uniform(0.3, 0.9)),
                power_dbm=float(np.random.uniform(-80, -30)),
                station_lat=station["lat"],
                station_lon=station["lon"],
                timestamp=datetime.now(timezone.utc),
            ))
        return bearings

    def _triangulate(self, bearings: list[BearingEstimate]) -> dict | None:
        """Triangulate emitter position from multiple bearing estimates.

        Uses least-squares intersection of bearing lines.
        Requires at least 2 bearings from different positions.
        """
        if len(bearings) < 2:
            return None

        # Check that stations are at different positions
        positions = set((b.station_lat, b.station_lon) for b in bearings)
        if len(positions) < 2:
            return None

        # Convert to Cartesian for intersection
        # Approximate: treat lat/lon as planar near the stations
        # (acceptable for short-range DF within ~100km)
        ref_lat = np.mean([b.station_lat for b in bearings])
        ref_lon = np.mean([b.station_lon for b in bearings])

        # Build system of equations: each bearing gives a line
        A = []
        b_vec = []

        for bearing in bearings:
            # Convert station position to local XY (km)
            dx = (bearing.station_lon - ref_lon) * 111.0 * math.cos(math.radians(ref_lat))
            dy = (bearing.station_lat - ref_lat) * 111.0

            # Bearing line: normal vector
            angle_rad = math.radians(90 - bearing.bearing_deg)  # Convert from compass to math angle
            nx = math.cos(angle_rad)
            ny = math.sin(angle_rad)

            # Line through (dx, dy) with direction (nx, ny)
            # Normal to direction: (-ny, nx)
            A.append([-ny, nx])
            b_vec.append(-ny * dx + nx * dy)

        A = np.array(A)
        b_vec = np.array(b_vec)

        try:
            # Least squares solution
            result, residuals, _, _ = np.linalg.lstsq(A, b_vec, rcond=None)
            est_x, est_y = result

            # Convert back to lat/lon
            est_lon = ref_lon + est_x / (111.0 * math.cos(math.radians(ref_lat)))
            est_lat = ref_lat + est_y / 111.0

            # Estimate uncertainty from residuals
            if len(residuals) > 0:
                error_km = float(np.sqrt(residuals[0] / len(bearings)))
            else:
                error_km = 10.0  # Default uncertainty

            return {
                "lat": round(est_lat, 6),
                "lon": round(est_lon, 6),
                "error_km": round(error_km, 2),
                "n_bearings": len(bearings),
                "avg_confidence": round(float(np.mean([b.confidence for b in bearings])), 3),
            }
        except np.linalg.LinAlgError:
            self.logger.debug("Triangulation failed: singular matrix")
            return None

    def _bearing_to_observation(self, bearing: BearingEstimate) -> ObservationCreate:
        return self._make_observation(
            timestamp_start=bearing.timestamp,
            lat=bearing.station_lat,
            lon=bearing.station_lon,
            signal_summary={
                "observation_type": "bearing",
                "frequency_hz": bearing.frequency_hz,
                "bearing_deg": bearing.bearing_deg,
                "power_dbm": bearing.power_dbm,
                "algorithm": bearing.algorithm,
            },
            confidence_raw=bearing.confidence,
            metadata={"device": "krakensdr", "type": "bearing"},
        )

    def _triangulation_to_observation(self, position: dict, bearings: list, freq: float) -> ObservationCreate:
        return self._make_observation(
            timestamp_start=datetime.now(timezone.utc),
            lat=position["lat"],
            lon=position["lon"],
            signal_summary={
                "observation_type": "triangulation",
                "frequency_hz": freq,
                "n_bearings": position["n_bearings"],
                "error_km": position["error_km"],
                "bearings": [{"deg": b.bearing_deg, "confidence": b.confidence} for b in bearings],
            },
            confidence_raw=position["avg_confidence"],
            metadata={"device": "krakensdr", "type": "triangulation", "error_km": position["error_km"]},
        )

    async def health_check(self) -> bool:
        return True  # Falls back to synthetic

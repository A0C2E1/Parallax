"""Spatiotemporal clustering engine using HDBSCAN.

Discovers correlated observation clusters across multiple sources by
jointly clustering on normalised ``(time, latitude, longitude)`` tuples.

HDBSCAN over DBSCAN because:

* No need to specify cluster count a priori.
* Handles varying density (dense urban vs sparse rural).
* Produces per-point membership probabilities.
* Labels outliers (noise) explicitly.

Pipeline:

1. Filter observations to valid (lat, lon, timestamp).
2. Normalise features: time (hours from window start), lat/lon (scaled by km).
3. Run HDBSCAN with configurable ``min_cluster_size`` / ``min_samples``.
4. Post-process: compute cluster quality from membership probability,
   source diversity, domain diversity, and temporal tightness.
5. Convert high-quality clusters to ``CandidateEventCreate``.
"""

from __future__ import annotations

import logging
from dataclasses import dataclass, field
from datetime import datetime

import hdbscan
import numpy as np

from services.shared.geo_utils import haversine
from services.shared.schemas import AlertTier, CandidateEventCreate, ObservationRead

logger = logging.getLogger("spatiotemporal_clustering")

# Source-type → analytical domain
_DOMAIN_MAP: dict[str, str] = {
    "api_acled": "conflict",
    "api_gdelt": "conflict",
    "historical_conflict": "conflict",
    "api_firms": "thermal",
    "api_noaa": "environmental",
    "api_adsb": "flight",
    "api_ais": "maritime",
    "iss_ephemeris": "orbital",
    "api_radiation": "radiation",
    "api_gps_jamming": "electronic_warfare",
    "wifi_csi": "rf_local",
    "rf_flipper": "rf_local",
    "sdr_hackrf": "sdr",
    "sdr_kraken": "sdr",
    "api_external": "other",
}


# ======================================================================
# Cluster dataclass
# ======================================================================


@dataclass
class ObservationCluster:
    """A discovered group of correlated observations."""

    cluster_id: int
    observations: list[ObservationRead]
    center_lat: float
    center_lon: float
    time_start: datetime
    time_end: datetime
    source_types: set[str] = field(default_factory=set)
    domains: set[str] = field(default_factory=set)
    membership_probabilities: list[float] = field(default_factory=list)
    cluster_quality: float = 0.0
    spatial_radius_km: float = 0.0
    temporal_span_seconds: float = 0.0


# ======================================================================
# Clusterer
# ======================================================================


class SpatiotemporalClusterer:
    """HDBSCAN-based spatiotemporal clustering."""

    def __init__(
        self,
        min_cluster_size: int = 3,
        min_samples: int = 2,
        spatial_weight: float = 1.0,
        temporal_weight: float = 0.5,
        time_scale_hours: float = 24.0,
        spatial_scale_km: float = 100.0,
    ) -> None:
        self.min_cluster_size = min_cluster_size
        self.min_samples = min_samples
        self.spatial_weight = spatial_weight
        self.temporal_weight = temporal_weight
        self.time_scale_hours = time_scale_hours
        self.spatial_scale_km = spatial_scale_km

    # ------------------------------------------------------------------
    # Clustering
    # ------------------------------------------------------------------

    def cluster(
        self, observations: list[ObservationRead]
    ) -> list[ObservationCluster]:
        """Run HDBSCAN, return clusters sorted by quality (best first)."""
        valid = [
            o
            for o in observations
            if o.lat is not None
            and o.lon is not None
            and o.timestamp_start is not None
        ]

        if len(valid) < self.min_cluster_size:
            return []

        logger.info("Clustering %d observations …", len(valid))

        features = self._feature_matrix(valid)

        clusterer = hdbscan.HDBSCAN(
            min_cluster_size=self.min_cluster_size,
            min_samples=self.min_samples,
            metric="euclidean",
            cluster_selection_method="eom",
            prediction_data=True,
        )
        labels = clusterer.fit_predict(features)
        probs = clusterer.probabilities_

        unique = set(labels)
        unique.discard(-1)
        n_noise = int((labels == -1).sum())
        logger.info("Found %d clusters, %d noise", len(unique), n_noise)

        clusters: list[ObservationCluster] = []
        for cid in unique:
            mask = labels == cid
            c_obs = [valid[i] for i in range(len(valid)) if mask[i]]
            c_probs = [float(probs[i]) for i in range(len(valid)) if mask[i]]
            clusters.append(self._build(int(cid), c_obs, c_probs))

        clusters.sort(key=lambda c: c.cluster_quality, reverse=True)
        return clusters

    # ------------------------------------------------------------------
    # Feature construction
    # ------------------------------------------------------------------

    def _feature_matrix(
        self, observations: list[ObservationRead]
    ) -> np.ndarray:
        times = [o.timestamp_start for o in observations]
        t0 = min(times)
        deg_per_scale = self.spatial_scale_km / 111.0

        X = np.zeros((len(observations), 3), dtype=np.float64)
        for i, obs in enumerate(observations):
            t_h = (obs.timestamp_start - t0).total_seconds() / 3600.0
            X[i, 0] = (t_h / self.time_scale_hours) * self.temporal_weight
            X[i, 1] = (obs.lat / deg_per_scale) * self.spatial_weight
            X[i, 2] = (obs.lon / deg_per_scale) * self.spatial_weight

        return X

    # ------------------------------------------------------------------
    # Cluster construction
    # ------------------------------------------------------------------

    def _build(
        self,
        cluster_id: int,
        observations: list[ObservationRead],
        probs: list[float],
    ) -> ObservationCluster:
        lats = [o.lat for o in observations]
        lons = [o.lon for o in observations]
        times = [o.timestamp_start for o in observations]

        c_lat = float(np.mean(lats))
        c_lon = float(np.mean(lons))

        max_dist = max(
            (haversine(c_lat, c_lon, la, lo) for la, lo in zip(lats, lons)),
            default=0.0,
        )

        sources: set[str] = set()
        domains: set[str] = set()
        for o in observations:
            st = o.source_type if isinstance(o.source_type, str) else o.source_type.value
            sources.add(st)
            domains.add(_DOMAIN_MAP.get(st, "other"))

        span_s = (max(times) - min(times)).total_seconds()
        avg_p = float(np.mean(probs))
        src_div = min(len(sources) / 3.0, 1.0)
        dom_div = min(len(domains) / 2.0, 1.0)
        tightness = max(0.0, 1.0 - span_s / (self.time_scale_hours * 3600))

        quality = 0.3 * avg_p + 0.3 * dom_div + 0.2 * src_div + 0.2 * tightness

        return ObservationCluster(
            cluster_id=cluster_id,
            observations=observations,
            center_lat=c_lat,
            center_lon=c_lon,
            time_start=min(times),
            time_end=max(times),
            source_types=sources,
            domains=domains,
            membership_probabilities=probs,
            cluster_quality=round(quality, 4),
            spatial_radius_km=round(max_dist, 2),
            temporal_span_seconds=round(span_s, 1),
        )

    # ------------------------------------------------------------------
    # Cluster → CandidateEvent conversion
    # ------------------------------------------------------------------

    def clusters_to_events(
        self,
        clusters: list[ObservationCluster],
        quality_threshold: float = 0.4,
        model_version: str = "hdbscan-v0.1",
    ) -> list[CandidateEventCreate]:
        """Convert high-quality clusters to Candidate Events."""
        events: list[CandidateEventCreate] = []

        for c in clusters:
            if c.cluster_quality < quality_threshold:
                continue

            tier = (
                AlertTier.FLASH
                if len(c.domains) >= 3 and c.cluster_quality > 0.7
                else AlertTier.PRIORITY
                if len(c.domains) >= 2 and c.cluster_quality > 0.5
                else AlertTier.ROUTINE
            )

            obs_ids = [
                o.observation_id
                for o in c.observations
                if hasattr(o, "observation_id") and o.observation_id
            ]

            events.append(
                CandidateEventCreate(
                    event_type_candidate="spatiotemporal_cluster",
                    alert_tier=tier,
                    time_window_start=c.time_start,
                    time_window_end=c.time_end,
                    lat=c.center_lat,
                    lon=c.center_lon,
                    location_radius_m=c.spatial_radius_km * 1000,
                    source_count=len(c.observations),
                    domain_count=len(c.domains),
                    supporting_observations=obs_ids or None,
                    confidence_score=c.cluster_quality,
                    model_version=model_version,
                    explanation_summary=(
                        f"Spatiotemporal cluster: {len(c.observations)} obs "
                        f"from {len(c.source_types)} sources across "
                        f"{len(c.domains)} domains "
                        f"({', '.join(sorted(c.domains))}) within "
                        f"{c.spatial_radius_km:.1f} km and "
                        f"{c.temporal_span_seconds / 3600:.1f} h"
                    ),
                    explanation_detail={
                        "cluster_id": c.cluster_id,
                        "cluster_quality": c.cluster_quality,
                        "source_types": sorted(c.source_types),
                        "domains": sorted(c.domains),
                        "observation_count": len(c.observations),
                        "spatial_radius_km": c.spatial_radius_km,
                        "temporal_span_seconds": c.temporal_span_seconds,
                        "avg_membership_probability": round(
                            float(np.mean(c.membership_probabilities)), 4
                        ),
                    },
                )
            )

        return events

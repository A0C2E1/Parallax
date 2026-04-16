"""Graph-based event linking across sources and time windows.

Builds a ``networkx.Graph`` where:

* **Nodes**: observations (with source type, domain, coordinates, timestamp)
* **Edges**: relationships weighted by spatial proximity and temporal
  overlap, with a cross-domain bonus.

Graph analysis reveals:

* **Connected components** → groups of related observations across sources.
* **Central nodes** → observations that bridge multiple source types.
* **Orphan observations** → isolated points with no corroboration.
"""

from __future__ import annotations

import logging
from collections import defaultdict
from dataclasses import dataclass, field
from datetime import timedelta
from typing import Any

import networkx as nx
import numpy as np

from services.shared.geo_utils import haversine
from services.shared.schemas import AlertTier, CandidateEventCreate, ObservationRead

logger = logging.getLogger("event_graph")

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
# Data types
# ======================================================================


@dataclass
class EventLink:
    """An edge in the event graph."""

    source_id: str
    target_id: str
    link_type: str  # spatial_temporal_proximity, same_cluster, causal
    weight: float  # 0–1
    distance_km: float | None = None
    time_delta_hours: float | None = None


@dataclass
class LinkedEventGroup:
    """A connected component in the event graph."""

    group_id: int
    observations: list[ObservationRead] = field(default_factory=list)
    candidate_events: list[Any] = field(default_factory=list)
    links: list[EventLink] = field(default_factory=list)
    source_types: set[str] = field(default_factory=set)
    domains: set[str] = field(default_factory=set)
    time_span: timedelta = field(default_factory=timedelta)
    spatial_extent_km: float = 0.0
    centrality_scores: dict[str, float] = field(default_factory=dict)


# ======================================================================
# Builder
# ======================================================================


class EventGraphBuilder:
    """Build and analyse observation relationship graphs."""

    def __init__(
        self,
        spatial_threshold_km: float = 50.0,
        temporal_threshold_hours: float = 24.0,
    ) -> None:
        self.spatial_threshold = spatial_threshold_km
        self.temporal_threshold = temporal_threshold_hours

    # ------------------------------------------------------------------
    # Graph construction
    # ------------------------------------------------------------------

    def build_graph(self, observations: list[ObservationRead]) -> nx.Graph:
        """Create an undirected graph linking cross-source observations."""
        G = nx.Graph()

        geo = [
            (i, o)
            for i, o in enumerate(observations)
            if o.lat is not None
            and o.lon is not None
            and o.timestamp_start is not None
        ]

        if not geo:
            return G

        logger.info("Building graph from %d observations …", len(geo))

        # Nodes
        for idx, obs in geo:
            st = (
                obs.source_type
                if isinstance(obs.source_type, str)
                else obs.source_type.value
            )
            nid = f"obs_{idx}"
            G.add_node(
                nid,
                type="observation",
                source_type=st,
                domain=_DOMAIN_MAP.get(st, "other"),
                lat=obs.lat,
                lon=obs.lon,
                timestamp=obs.timestamp_start,
                confidence=obs.confidence_raw or 0.5,
                observation=obs,
            )

        # Edges (spatial grid for O(n) instead of O(n²))
        grid = _spatial_grid(geo)
        edge_count = 0

        for idx_a, obs_a in geo:
            nid_a = f"obs_{idx_a}"
            st_a = G.nodes[nid_a]["source_type"]
            dom_a = G.nodes[nid_a]["domain"]

            for idx_b, obs_b in _grid_neighbours(grid, obs_a):
                if idx_b <= idx_a:
                    continue
                nid_b = f"obs_{idx_b}"
                st_b = G.nodes[nid_b]["source_type"]

                if st_a == st_b:
                    continue  # same-source edges are uninteresting

                dt_h = abs(
                    (obs_a.timestamp_start - obs_b.timestamp_start).total_seconds()
                ) / 3600
                if dt_h > self.temporal_threshold:
                    continue

                dist = haversine(obs_a.lat, obs_a.lon, obs_b.lat, obs_b.lon)
                if dist > self.spatial_threshold:
                    continue

                w = 0.5 * (1 - dist / self.spatial_threshold) + 0.5 * (
                    1 - dt_h / self.temporal_threshold
                )

                dom_b = G.nodes[nid_b]["domain"]
                cross = dom_a != dom_b
                if cross:
                    w = min(w * 1.3, 1.0)

                G.add_edge(
                    nid_a,
                    nid_b,
                    weight=round(w, 4),
                    link_type="spatial_temporal_proximity",
                    distance_km=round(dist, 2),
                    time_delta_hours=round(dt_h, 2),
                    cross_domain=cross,
                )
                edge_count += 1

        logger.info(
            "Graph: %d nodes, %d edges", G.number_of_nodes(), edge_count
        )
        return G

    # ------------------------------------------------------------------
    # Connected-component analysis
    # ------------------------------------------------------------------

    def find_linked_groups(
        self, G: nx.Graph, min_group_size: int = 2
    ) -> list[LinkedEventGroup]:
        """Extract connected components as linked event groups."""
        groups: list[LinkedEventGroup] = []

        for gid, component in enumerate(nx.connected_components(G)):
            if len(component) < min_group_size:
                continue

            sub = G.subgraph(component)

            obs_list: list[ObservationRead] = []
            sources: set[str] = set()
            domains: set[str] = set()
            lats: list[float] = []
            lons: list[float] = []
            times: list = []

            for n in component:
                d = G.nodes[n]
                if "observation" in d:
                    obs_list.append(d["observation"])
                sources.add(d.get("source_type", "unknown"))
                domains.add(d.get("domain", "other"))
                if d.get("lat") is not None:
                    lats.append(d["lat"])
                    lons.append(d["lon"])
                if d.get("timestamp") is not None:
                    times.append(d["timestamp"])

            if not times:
                continue

            try:
                centr = nx.degree_centrality(sub)
            except Exception:
                centr = {n: 0.0 for n in component}

            extent = 0.0
            if len(lats) > 1:
                cl, clo = float(np.mean(lats)), float(np.mean(lons))
                extent = max(
                    haversine(cl, clo, la, lo) for la, lo in zip(lats, lons)
                )

            links = [
                EventLink(
                    source_id=u,
                    target_id=v,
                    link_type=ed.get("link_type", "unknown"),
                    weight=ed.get("weight", 0),
                    distance_km=ed.get("distance_km"),
                    time_delta_hours=ed.get("time_delta_hours"),
                )
                for u, v, ed in sub.edges(data=True)
            ]

            groups.append(
                LinkedEventGroup(
                    group_id=gid,
                    observations=obs_list,
                    links=links,
                    source_types=sources,
                    domains=domains,
                    time_span=max(times) - min(times),
                    spatial_extent_km=round(extent, 2),
                    centrality_scores=centr,
                )
            )

        groups.sort(
            key=lambda g: len(g.domains) * len(g.observations), reverse=True
        )
        logger.info(
            "Found %d linked groups (≥%d nodes)", len(groups), min_group_size
        )
        return groups

    # ------------------------------------------------------------------
    # Group → CandidateEvent
    # ------------------------------------------------------------------

    def groups_to_events(
        self,
        groups: list[LinkedEventGroup],
        min_domains: int = 2,
        model_version: str = "graph-v0.1",
    ) -> list[CandidateEventCreate]:
        events: list[CandidateEventCreate] = []

        for g in groups:
            if len(g.domains) < min_domains:
                continue

            tier = (
                AlertTier.FLASH
                if len(g.domains) >= 3
                else AlertTier.PRIORITY
                if len(g.domains) >= 2 and len(g.observations) >= 5
                else AlertTier.ROUTINE
            )

            lats = [o.lat for o in g.observations if o.lat is not None]
            lons = [o.lon for o in g.observations if o.lon is not None]
            times = [
                o.timestamp_start
                for o in g.observations
                if o.timestamp_start is not None
            ]
            if not lats or not times:
                continue

            top = max(
                g.centrality_scores.items(),
                key=lambda x: x[1],
                default=("", 0),
            )

            conf = min(
                0.4 + 0.15 * len(g.domains) + 0.05 * min(len(g.observations), 10),
                0.95,
            )

            events.append(
                CandidateEventCreate(
                    event_type_candidate="graph_linked_event",
                    alert_tier=tier,
                    time_window_start=min(times),
                    time_window_end=max(times),
                    lat=float(np.mean(lats)),
                    lon=float(np.mean(lons)),
                    location_radius_m=g.spatial_extent_km * 1000,
                    source_count=len(g.observations),
                    domain_count=len(g.domains),
                    confidence_score=round(conf, 4),
                    model_version=model_version,
                    explanation_summary=(
                        f"Graph-linked event: {len(g.observations)} obs from "
                        f"{len(g.domains)} domains "
                        f"({', '.join(sorted(g.domains))}) "
                        f"connected by {len(g.links)} links"
                    ),
                    explanation_detail={
                        "group_id": g.group_id,
                        "source_types": sorted(g.source_types),
                        "domains": sorted(g.domains),
                        "link_count": len(g.links),
                        "spatial_extent_km": g.spatial_extent_km,
                        "time_span_hours": round(
                            g.time_span.total_seconds() / 3600, 2
                        ),
                        "top_central_node": top[0],
                    },
                )
            )

        return events


# ======================================================================
# Spatial grid helpers
# ======================================================================

_CELL_DEG = 1.0


def _spatial_grid(
    observations: list[tuple[int, ObservationRead]],
) -> dict[tuple[int, int], list[tuple[int, ObservationRead]]]:
    grid: dict[tuple[int, int], list] = defaultdict(list)
    for idx, obs in observations:
        cell = (int(obs.lat / _CELL_DEG), int(obs.lon / _CELL_DEG))
        grid[cell].append((idx, obs))
    return grid


def _grid_neighbours(
    grid: dict, obs: ObservationRead
) -> list[tuple[int, ObservationRead]]:
    center = (int(obs.lat / _CELL_DEG), int(obs.lon / _CELL_DEG))
    result: list = []
    for di in range(-2, 3):
        for dj in range(-2, 3):
            result.extend(grid.get((center[0] + di, center[1] + dj), []))
    return result

"""Temporal event chain detection.

Discovers ordered sequences of correlated events across sources and time.
Unlike spatial clustering (simultaneous co-located events), chain detection
finds SEQUENTIAL patterns:

Examples:
- Missile launch (ACLED) -> thermal signature (FIRMS, +2h) -> flight diversion (ADS-B, +1h)
- GPS jamming zone -> flight anomaly (+30min) -> conflict event (+6h)
- Repeated shelling at same location every ~24h

Detection approach:
1. Define chain templates (expected sequences with timing constraints)
2. Scan candidate events for sequences matching templates
3. Score matches by timing precision, spatial coherence, source diversity
4. Rank discovered chains by confidence
"""

from __future__ import annotations

import logging
import uuid
from dataclasses import dataclass, field
from datetime import datetime, timedelta, timezone

from services.shared.geo_utils import haversine
from services.shared.schemas import AlertTier, CandidateEventCreate


@dataclass
class ChainLink:
    """A single event in a chain."""
    observation: object  # ObservationRead or dict
    source_domain: str
    event_type: str
    timestamp: datetime
    lat: float | None = None
    lon: float | None = None
    confidence: float = 0.5


@dataclass
class ChainTemplate:
    """Defines an expected temporal event sequence."""
    template_id: str
    name: str
    description: str
    links: list[dict]  # Ordered steps: {domain, event_types, min/max_delay_hours, max_distance_km, required}
    min_confidence: float = 0.4
    severity: str = "priority"


@dataclass
class DiscoveredChain:
    """A detected event chain matching a template."""
    chain_id: str
    template_id: str | None
    template_name: str
    links: list[ChainLink]
    confidence: float
    spatial_coherence: float
    temporal_precision: float
    total_duration_hours: float
    center_lat: float | None = None
    center_lon: float | None = None


# ---------------------------------------------------------------------------
# Default chain templates (known conflict patterns)
# ---------------------------------------------------------------------------

DEFAULT_TEMPLATES = [
    ChainTemplate(
        template_id="missile_strike_pattern",
        name="Missile Strike Pattern",
        description="Launch indicator -> thermal signature -> conflict report",
        links=[
            {"domain": "conflict", "event_types": ["missile", "explosion", "airstrike"],
             "min_delay_hours": 0, "max_delay_hours": 0, "max_distance_km": 100, "required": True},
            {"domain": "thermal", "event_types": [],
             "min_delay_hours": 0, "max_delay_hours": 4, "max_distance_km": 30, "required": False},
            {"domain": "conflict", "event_types": ["missile", "explosion", "impact"],
             "min_delay_hours": 0, "max_delay_hours": 2, "max_distance_km": 50, "required": False},
        ],
        min_confidence=0.5,
        severity="flash",
    ),
    ChainTemplate(
        template_id="ew_precursor",
        name="Electronic Warfare Precursor",
        description="GPS jamming -> flight anomaly -> conflict event",
        links=[
            {"domain": "electronic_warfare", "event_types": [],
             "min_delay_hours": 0, "max_delay_hours": 0, "max_distance_km": 150, "required": True},
            {"domain": "flight", "event_types": [],
             "min_delay_hours": 0, "max_delay_hours": 2, "max_distance_km": 100, "required": False},
            {"domain": "conflict", "event_types": [],
             "min_delay_hours": 0, "max_delay_hours": 12, "max_distance_km": 100, "required": True},
        ],
        min_confidence=0.4,
        severity="priority",
    ),
    ChainTemplate(
        template_id="drone_campaign",
        name="Drone Campaign Pattern",
        description="Multiple drone events at same target over hours",
        links=[
            {"domain": "conflict", "event_types": ["drone"],
             "min_delay_hours": 0, "max_delay_hours": 0, "max_distance_km": 20, "required": True},
            {"domain": "conflict", "event_types": ["drone", "explosion"],
             "min_delay_hours": 1, "max_delay_hours": 12, "max_distance_km": 20, "required": True},
            {"domain": "thermal", "event_types": [],
             "min_delay_hours": 0, "max_delay_hours": 6, "max_distance_km": 30, "required": False},
        ],
        min_confidence=0.4,
        severity="priority",
    ),
    ChainTemplate(
        template_id="escalation_sequence",
        name="Escalation Sequence",
        description="Low-intensity event followed by major strike",
        links=[
            {"domain": "conflict", "event_types": ["artillery", "shelling"],
             "min_delay_hours": 0, "max_delay_hours": 0, "max_distance_km": 50, "required": True},
            {"domain": "conflict", "event_types": ["airstrike", "missile", "explosion"],
             "min_delay_hours": 2, "max_delay_hours": 48, "max_distance_km": 50, "required": True},
            {"domain": "thermal", "event_types": [],
             "min_delay_hours": 0, "max_delay_hours": 6, "max_distance_km": 30, "required": False},
        ],
        min_confidence=0.35,
        severity="priority",
    ),
    ChainTemplate(
        template_id="maritime_incident",
        name="Maritime Incident Pattern",
        description="Maritime anomaly -> conflict report -> flight response",
        links=[
            {"domain": "maritime", "event_types": [],
             "min_delay_hours": 0, "max_delay_hours": 0, "max_distance_km": 200, "required": True},
            {"domain": "conflict", "event_types": [],
             "min_delay_hours": 0, "max_delay_hours": 24, "max_distance_km": 200, "required": True},
            {"domain": "flight", "event_types": [],
             "min_delay_hours": 0, "max_delay_hours": 12, "max_distance_km": 300, "required": False},
        ],
        min_confidence=0.35,
        severity="priority",
    ),
]


# ---------------------------------------------------------------------------
# Chain detector
# ---------------------------------------------------------------------------

class ChainDetector:
    """Detects temporal event chains from observations."""

    DOMAIN_MAP = {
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
    }

    def __init__(self, templates: list[ChainTemplate] | None = None):
        self.templates = templates or DEFAULT_TEMPLATES
        self.logger = logging.getLogger("chain_detector")

    def detect_chains(self, observations: list) -> list[DiscoveredChain]:
        """Scan observations for temporal event chains matching templates."""
        if len(observations) < 2:
            return []

        by_domain = self._index_by_domain(observations)
        all_chains = []

        for template in self.templates:
            chains = self._match_template(template, by_domain)
            all_chains.extend(chains)

        all_chains = self._deduplicate(all_chains)
        all_chains.sort(key=lambda c: -c.confidence)

        self.logger.info(
            "Detected %d event chains from %d observations",
            len(all_chains), len(observations),
        )
        return all_chains

    def _index_by_domain(self, observations: list) -> dict[str, list[ChainLink]]:
        """Group observations by domain as sorted ChainLinks."""
        by_domain: dict[str, list[ChainLink]] = {}

        for obs in observations:
            if obs.timestamp_start is None:
                continue
            source = obs.source_type if isinstance(obs.source_type, str) else obs.source_type.value
            domain = self.DOMAIN_MAP.get(source, "other")

            ss = obs.signal_summary or {}
            event_type = ss.get("event_type", ss.get("sub_event_type", source))
            if isinstance(event_type, str):
                event_type = event_type.lower()

            link = ChainLink(
                observation=obs,
                source_domain=domain,
                event_type=event_type or "",
                timestamp=obs.timestamp_start,
                lat=obs.lat,
                lon=obs.lon,
                confidence=obs.confidence_raw or 0.5,
            )
            by_domain.setdefault(domain, []).append(link)

        for domain in by_domain:
            by_domain[domain].sort(key=lambda l: l.timestamp)

        return by_domain

    def _match_template(self, template: ChainTemplate,
                        by_domain: dict) -> list[DiscoveredChain]:
        """Find observation sequences matching a chain template."""
        chains = []
        first_step = template.links[0]
        anchors = by_domain.get(first_step["domain"], [])

        event_types = first_step.get("event_types", [])
        if event_types:
            anchors = [l for l in anchors if any(et in l.event_type for et in event_types)]

        for anchor in anchors:
            chain_links = [anchor]
            valid = True

            for step_idx in range(1, len(template.links)):
                step = template.links[step_idx]
                match = self._find_next_link(chain_links[-1], step, by_domain)

                if match:
                    chain_links.append(match)
                elif step.get("required", True):
                    valid = False
                    break

            if valid and len(chain_links) >= 2:
                chain = self._build_chain(template, chain_links)
                if chain.confidence >= template.min_confidence:
                    chains.append(chain)

        return chains

    def _find_next_link(self, anchor: ChainLink, step: dict,
                        by_domain: dict) -> ChainLink | None:
        """Find the best matching next link for a chain step."""
        candidates = by_domain.get(step["domain"], [])
        min_delay = timedelta(hours=step.get("min_delay_hours", 0))
        max_delay = timedelta(hours=step.get("max_delay_hours", 24))
        max_dist = step.get("max_distance_km", 100)
        event_types = step.get("event_types", [])

        best = None
        best_score = 0.0

        for c in candidates:
            dt = c.timestamp - anchor.timestamp
            if dt < min_delay or dt > max_delay:
                continue
            if event_types and not any(et in c.event_type for et in event_types):
                continue

            # Spatial score
            if anchor.lat is not None and c.lat is not None:
                dist = haversine(anchor.lat, anchor.lon, c.lat, c.lon)
                if dist > max_dist:
                    continue
                spatial = 1.0 - dist / max_dist
            else:
                spatial = 0.5

            # Temporal score
            max_s = max_delay.total_seconds()
            temporal = 1.0 - (dt.total_seconds() / max_s) if max_s > 0 else 1.0

            score = 0.5 * spatial + 0.3 * temporal + 0.2 * c.confidence
            if score > best_score:
                best_score = score
                best = c

        return best

    def _build_chain(self, template: ChainTemplate,
                     links: list[ChainLink]) -> DiscoveredChain:
        """Construct a DiscoveredChain from matched links."""
        lats = [l.lat for l in links if l.lat is not None]
        lons = [l.lon for l in links if l.lon is not None]

        if len(lats) >= 2:
            center_lat = sum(lats) / len(lats)
            center_lon = sum(lons) / len(lons)
            max_spread = max(
                haversine(center_lat, center_lon, l.lat, l.lon)
                for l in links if l.lat is not None
            )
            spatial_coherence = max(0.0, 1.0 - max_spread / 200)
        else:
            center_lat = lats[0] if lats else None
            center_lon = lons[0] if lons else None
            spatial_coherence = 0.5

        # Temporal precision
        temporal_scores = []
        for i in range(1, len(links)):
            step = template.links[min(i, len(template.links) - 1)]
            max_delay_s = step.get("max_delay_hours", 24) * 3600
            actual_s = (links[i].timestamp - links[i - 1].timestamp).total_seconds()
            if max_delay_s > 0:
                temporal_scores.append(max(0.0, 1.0 - actual_s / max_delay_s))
        temporal_precision = (
            sum(temporal_scores) / len(temporal_scores) if temporal_scores else 0.5
        )

        duration_h = (links[-1].timestamp - links[0].timestamp).total_seconds() / 3600

        avg_conf = sum(l.confidence for l in links) / len(links)
        completeness = len(links) / len(template.links)
        confidence = min(
            0.3 * avg_conf + 0.3 * spatial_coherence + 0.2 * temporal_precision + 0.2 * completeness,
            0.95,
        )

        return DiscoveredChain(
            chain_id=str(uuid.uuid4())[:12],
            template_id=template.template_id,
            template_name=template.name,
            links=links,
            confidence=round(confidence, 4),
            spatial_coherence=round(spatial_coherence, 4),
            temporal_precision=round(temporal_precision, 4),
            total_duration_hours=round(duration_h, 2),
            center_lat=center_lat,
            center_lon=center_lon,
        )

    def _deduplicate(self, chains: list[DiscoveredChain]) -> list[DiscoveredChain]:
        """Remove chains sharing >50% of their observations."""
        if len(chains) <= 1:
            return chains

        chains.sort(key=lambda c: -c.confidence)
        kept = []
        used = set()

        for chain in chains:
            obs_ids = {id(l.observation) for l in chain.links}
            overlap = len(obs_ids & used) / len(obs_ids) if obs_ids else 0
            if overlap < 0.5:
                kept.append(chain)
                used.update(obs_ids)

        return kept

    def chains_to_events(self, chains: list[DiscoveredChain],
                         model_version: str = "chains-v0.1") -> list[CandidateEventCreate]:
        """Convert discovered chains to Candidate Events."""
        tier_map = {"flash": AlertTier.FLASH, "priority": AlertTier.PRIORITY, "routine": AlertTier.ROUTINE}
        events = []

        for chain in chains:
            template = next((t for t in self.templates if t.template_id == chain.template_id), None)
            tier = tier_map.get(template.severity if template else "routine", AlertTier.ROUTINE)
            if chain.confidence > 0.8 and len(chain.links) >= 3:
                tier = AlertTier.FLASH

            domains = sorted(set(l.source_domain for l in chain.links))

            events.append(CandidateEventCreate(
                event_type_candidate=f"chain_{chain.template_id or 'discovered'}",
                alert_tier=tier,
                time_window_start=chain.links[0].timestamp,
                time_window_end=chain.links[-1].timestamp,
                lat=chain.center_lat,
                lon=chain.center_lon,
                source_count=len(chain.links),
                domain_count=len(domains),
                confidence_score=chain.confidence,
                model_version=model_version,
                explanation_summary=(
                    f"Event chain '{chain.template_name}': {len(chain.links)} events "
                    f"across {len(domains)} domain(s) over {chain.total_duration_hours:.1f}h. "
                    f"Sequence: {' -> '.join(l.source_domain for l in chain.links)}"
                ),
                explanation_detail={
                    "chain_id": chain.chain_id,
                    "template_id": chain.template_id,
                    "template_name": chain.template_name,
                    "link_count": len(chain.links),
                    "domains": domains,
                    "spatial_coherence": chain.spatial_coherence,
                    "temporal_precision": chain.temporal_precision,
                    "duration_hours": chain.total_duration_hours,
                    "links": [
                        {
                            "domain": l.source_domain,
                            "event_type": l.event_type,
                            "timestamp": l.timestamp.isoformat(),
                            "lat": l.lat,
                            "lon": l.lon,
                            "confidence": l.confidence,
                        }
                        for l in chain.links
                    ],
                },
            ))

        return events

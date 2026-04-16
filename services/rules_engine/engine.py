"""Rules engine — deterministic, composable, explainable event detection.

Design principles:

* **Deterministic**: no randomness, no ML. Same input → same output.
* **Composable**: rules can be combined with AND/OR logic.
* **Explainable**: every trigger produces a human-readable explanation
  *and* a structured explanation_detail dict for the evidence panel.
* **Prioritised**: evaluated in ascending priority order (lower = first).
* **Fail-safe**: a crashing rule never blocks other rules.

Usage::

    engine = RulesEngine()
    engine.register(SomeRule())
    matches = engine.evaluate(context)
    events  = engine.matches_to_candidate_events(matches)
"""

from __future__ import annotations

import abc
import logging
from dataclasses import dataclass, field
from datetime import datetime, timedelta, timezone
from enum import Enum
from typing import Any

from services.shared.schemas import (
    AlertTier,
    CandidateEventCreate,
    ObservationCreate,
    ObservationRead,
    SourceType,
)


# ======================================================================
# Data types
# ======================================================================


class RuleSeverity(str, Enum):
    """Maps directly to alert tiers."""

    CRITICAL = "flash"     # Multi-domain, high confidence
    WARNING = "priority"   # Strong single-domain or moderate cross-domain
    INFO = "routine"       # Single source, low-moderate confidence


_TIER_ORDER = {"flash": 0, "priority": 1, "routine": 2}


@dataclass
class RuleMatch:
    """One rule firing on one set of observations."""

    rule_id: str
    rule_name: str
    severity: RuleSeverity
    confidence: float  # 0.0 – 1.0

    matched_observations: list[ObservationRead | ObservationCreate]

    # Human-readable explanation, e.g.
    # "3 ACLED conflict events within 50 km and 2 h of FIRMS thermal detection"
    explanation: str

    # Structured explanation for the evidence panel UI
    explanation_detail: dict[str, Any]

    # Inferred event type, e.g. "conflict_thermal_correlation"
    event_type: str

    center_lat: float | None = None
    center_lon: float | None = None
    time_window_start: datetime | None = None
    time_window_end: datetime | None = None


@dataclass
class RuleContext:
    """Input context handed to every rule during evaluation.

    Pre-computes groupings so individual rules don't re-scan the list.
    """

    current_observations: list[ObservationRead]
    previous_observations: list[ObservationRead] | None = None

    sweep_id: str | None = None
    sweep_time: datetime = field(
        default_factory=lambda: datetime.now(timezone.utc),
    )

    # Pre-computed indexes (populated in __post_init__)
    observations_by_source: dict[str, list[ObservationRead]] = field(
        default_factory=dict,
    )
    observations_by_region: dict[str, list[ObservationRead]] = field(
        default_factory=dict,
    )

    def __post_init__(self) -> None:
        if not self.observations_by_source and self.current_observations:
            for obs in self.current_observations:
                source = (
                    obs.source_type
                    if isinstance(obs.source_type, str)
                    else obs.source_type.value
                )
                self.observations_by_source.setdefault(source, []).append(obs)


# ======================================================================
# Abstract base rule
# ======================================================================


class BaseRule(abc.ABC):
    """Every rule inherits from this and implements ``evaluate``."""

    rule_id: str
    rule_name: str
    description: str
    severity: RuleSeverity
    enabled: bool = True
    priority: int = 100  # lower = evaluated first

    @abc.abstractmethod
    def evaluate(self, context: RuleContext) -> list[RuleMatch]:
        """Return zero or more matches for the given context."""
        ...

    # ----- shared helpers -----

    @staticmethod
    def _compute_centroid(
        observations: list,
    ) -> tuple[float | None, float | None]:
        """Geographic centroid of observations that have lat/lon."""
        lats = [o.lat for o in observations if o.lat is not None]
        lons = [o.lon for o in observations if o.lon is not None]
        if not lats or not lons:
            return None, None
        return sum(lats) / len(lats), sum(lons) / len(lons)

    @staticmethod
    def _compute_time_window(
        observations: list,
    ) -> tuple[datetime, datetime]:
        """Earliest and latest ``timestamp_start``."""
        times = [o.timestamp_start for o in observations if o.timestamp_start]
        if not times:
            now = datetime.now(timezone.utc)
            return now, now
        return min(times), max(times)

    @staticmethod
    def _spatial_distance_km(
        lat1: float, lon1: float, lat2: float, lon2: float
    ) -> float:
        """Great-circle distance in km (delegates to shared util)."""
        from services.shared.geo_utils import haversine

        return haversine(lat1, lon1, lat2, lon2)


# ======================================================================
# Rules engine
# ======================================================================


class RulesEngine:
    """Evaluates all registered rules and converts matches to events."""

    def __init__(self) -> None:
        self.rules: list[BaseRule] = []
        self.logger = logging.getLogger("rules_engine")

    # ----- Registration -----

    def register(self, rule: BaseRule) -> None:
        """Register a rule, maintaining priority order."""
        self.rules.append(rule)
        self.rules.sort(key=lambda r: r.priority)
        self.logger.info(
            "Registered rule: %s (priority=%d, severity=%s)",
            rule.rule_id,
            rule.priority,
            rule.severity.value,
        )

    def register_all(self, rules: list[BaseRule]) -> None:
        for r in rules:
            self.register(r)

    def deregister(self, rule_id: str) -> BaseRule | None:
        """Remove a rule by ID. Returns the removed rule or None."""
        for i, r in enumerate(self.rules):
            if r.rule_id == rule_id:
                return self.rules.pop(i)
        return None

    # ----- Evaluation -----

    def evaluate(self, context: RuleContext) -> list[RuleMatch]:
        """Run every enabled rule and return all matches, sorted by urgency.

        A failing rule logs an error but never blocks other rules.
        """
        all_matches: list[RuleMatch] = []

        for rule in self.rules:
            if not rule.enabled:
                continue
            try:
                matches = rule.evaluate(context)
                if matches:
                    self.logger.info(
                        "Rule '%s' fired: %d match(es)", rule.rule_id, len(matches)
                    )
                    all_matches.extend(matches)
            except Exception:
                self.logger.error(
                    "Rule '%s' evaluation error", rule.rule_id, exc_info=True
                )

        # Sort: FLASH → PRIORITY → ROUTINE, then by confidence descending
        all_matches.sort(
            key=lambda m: (_TIER_ORDER.get(m.severity.value, 9), -m.confidence)
        )

        self.logger.info(
            "Evaluation complete: %d match(es) from %d observation(s)",
            len(all_matches),
            len(context.current_observations),
        )
        return all_matches

    # ----- Conversion to candidate events -----

    def matches_to_candidate_events(
        self,
        matches: list[RuleMatch],
        model_version: str = "rules-v0.1",
    ) -> list[CandidateEventCreate]:
        """Convert rule matches into ``CandidateEventCreate`` records."""
        events: list[CandidateEventCreate] = []

        for match in matches:
            t_start = match.time_window_start
            t_end = match.time_window_end
            if t_start is None or t_end is None:
                t_start, t_end = _time_window_from_observations(
                    match.matched_observations
                )

            # Domain count from source types
            domains: set[str] = set()
            obs_ids: list = []
            for obs in match.matched_observations:
                src = (
                    obs.source_type
                    if isinstance(obs.source_type, str)
                    else obs.source_type.value
                )
                domains.add(_source_to_domain(src))
                if hasattr(obs, "observation_id") and obs.observation_id:
                    obs_ids.append(obs.observation_id)

            events.append(
                CandidateEventCreate(
                    event_type_candidate=match.event_type,
                    alert_tier=AlertTier(match.severity.value),
                    time_window_start=t_start,
                    time_window_end=t_end,
                    lat=match.center_lat,
                    lon=match.center_lon,
                    location_radius_m=_estimate_radius_m(
                        match.matched_observations
                    ),
                    source_count=len(match.matched_observations),
                    domain_count=len(domains),
                    supporting_observations=obs_ids or None,
                    confidence_score=match.confidence,
                    model_version=model_version,
                    explanation_summary=match.explanation,
                    explanation_detail=match.explanation_detail,
                )
            )

        return events


# ======================================================================
# Module-level helpers
# ======================================================================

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


def _source_to_domain(source_type: str) -> str:
    return _DOMAIN_MAP.get(source_type, "other")


def _time_window_from_observations(
    observations: list,
) -> tuple[datetime, datetime]:
    times = [
        o.timestamp_start
        for o in observations
        if hasattr(o, "timestamp_start") and o.timestamp_start
    ]
    if not times:
        now = datetime.now(timezone.utc)
        return now, now + timedelta(minutes=1)
    return min(times), max(times)


def _estimate_radius_m(observations: list) -> float:
    """Estimate uncertainty radius in metres from observation spread."""
    from services.shared.geo_utils import haversine

    lats = [o.lat for o in observations if o.lat is not None]
    lons = [o.lon for o in observations if o.lon is not None]
    if len(lats) < 2:
        return 10_000.0  # default 10 km

    clat = sum(lats) / len(lats)
    clon = sum(lons) / len(lons)
    max_dist_km = max(
        haversine(clat, clon, lat, lon) for lat, lon in zip(lats, lons)
    )
    return max(max_dist_km * 1000.0, 1000.0)  # min 1 km

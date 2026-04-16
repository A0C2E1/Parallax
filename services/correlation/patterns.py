"""Pattern library for event signature matching.

A pattern is a generalized event signature describing what a specific type of
event "looks like" across multiple data sources. Unlike chain templates (temporal
sequences), patterns describe the multi-dimensional fingerprint of an event type.

Pattern structure:
- Expected source domains and their relative importance (weights)
- Spatial characteristics (point, area, linear)
- Temporal characteristics (instantaneous, sustained, periodic)
- Signal thresholds (FRP, fatalities, degradation ratio, etc.)
- Historical match statistics (confirmation rate)

Matching: score = weighted similarity across domain coverage, spatial fit,
temporal fit, and signal threshold checks.
"""

from __future__ import annotations

import json
import logging
from dataclasses import asdict, dataclass, field
from datetime import datetime, timezone
from pathlib import Path


@dataclass
class PatternSignature:
    """A named event signature in the pattern library."""

    pattern_id: str
    name: str
    description: str
    category: str  # military, natural_disaster, infrastructure, maritime, other

    # Domain expectations: domain -> importance weight (0-1)
    expected_domains: dict[str, float] = field(default_factory=dict)

    # Spatial characteristics
    spatial_type: str = "point"  # point, area, linear, distributed
    typical_radius_km: float = 50.0

    # Temporal characteristics
    temporal_type: str = "instantaneous"  # instantaneous, sustained, periodic
    typical_duration_hours: float = 1.0
    periodicity_hours: float | None = None

    # Signal thresholds (domain-specific)
    signal_thresholds: dict = field(default_factory=dict)

    # Match statistics (updated over time)
    times_matched: int = 0
    times_confirmed: int = 0
    last_matched: str | None = None
    avg_confidence_when_matched: float = 0.0

    # Metadata
    created_by: str = "system"
    created_at: str = ""

    def __post_init__(self):
        if not self.created_at:
            self.created_at = datetime.now(timezone.utc).isoformat()


# ---------------------------------------------------------------------------
# Pre-built pattern library
# ---------------------------------------------------------------------------

DEFAULT_PATTERNS = [
    PatternSignature(
        pattern_id="ballistic_missile_strike",
        name="Ballistic Missile Strike",
        description="High-energy impact with thermal signature, reported by conflict monitors",
        category="military",
        expected_domains={"conflict": 0.9, "thermal": 0.8, "flight": 0.2},
        spatial_type="point",
        typical_radius_km=10,
        temporal_type="instantaneous",
        typical_duration_hours=0.5,
        signal_thresholds={
            "thermal_frp_min": 200,
            "conflict_event_types": ["missile_impact", "explosion"],
        },
    ),
    PatternSignature(
        pattern_id="drone_swarm_attack",
        name="Drone Swarm Attack",
        description="Multiple sequential drone impacts over hours at nearby targets",
        category="military",
        expected_domains={"conflict": 0.9, "thermal": 0.6, "flight": 0.4, "electronic_warfare": 0.3},
        spatial_type="area",
        typical_radius_km=30,
        temporal_type="sustained",
        typical_duration_hours=4.0,
        signal_thresholds={
            "conflict_event_types": ["drone"],
            "min_events": 3,
        },
    ),
    PatternSignature(
        pattern_id="gps_jamming_zone",
        name="Active GPS Jamming Zone",
        description="Sustained GPS interference affecting multiple aircraft",
        category="military",
        expected_domains={"electronic_warfare": 0.9, "flight": 0.7},
        spatial_type="area",
        typical_radius_km=150,
        temporal_type="sustained",
        typical_duration_hours=12.0,
        signal_thresholds={
            "min_degraded_aircraft": 3,
            "degradation_ratio_min": 0.3,
        },
    ),
    PatternSignature(
        pattern_id="industrial_fire",
        name="Industrial Fire / Explosion",
        description="Large thermal event without conflict context",
        category="infrastructure",
        expected_domains={"thermal": 0.9, "environmental": 0.3},
        spatial_type="point",
        typical_radius_km=5,
        temporal_type="sustained",
        typical_duration_hours=6.0,
        signal_thresholds={
            "thermal_frp_min": 500,
            "conflict_absent": True,
        },
    ),
    PatternSignature(
        pattern_id="maritime_interdiction",
        name="Maritime Interdiction",
        description="Vessel stop with nearby military activity",
        category="maritime",
        expected_domains={"maritime": 0.9, "conflict": 0.5, "flight": 0.4},
        spatial_type="point",
        typical_radius_km=50,
        temporal_type="instantaneous",
        typical_duration_hours=2.0,
        signal_thresholds={"vessel_speed_drop": True},
    ),
    PatternSignature(
        pattern_id="artillery_barrage",
        name="Artillery Barrage",
        description="Multiple rapid artillery events in tight geographic cluster",
        category="military",
        expected_domains={"conflict": 0.95, "thermal": 0.4},
        spatial_type="area",
        typical_radius_km=15,
        temporal_type="sustained",
        typical_duration_hours=2.0,
        signal_thresholds={
            "conflict_event_types": ["artillery", "shelling"],
            "min_events": 5,
        },
    ),
]


# ---------------------------------------------------------------------------
# Pattern library
# ---------------------------------------------------------------------------


class PatternLibrary:
    """Manages the pattern library and scores events against patterns."""

    def __init__(self, library_path: str = "data/patterns/library.json"):
        self.library_path = Path(library_path)
        self.patterns: dict[str, PatternSignature] = {}
        self.logger = logging.getLogger("pattern_library")
        self._load()

    def _load(self):
        """Load patterns from disk, merge with defaults."""
        for p in DEFAULT_PATTERNS:
            self.patterns[p.pattern_id] = p

        if self.library_path.exists():
            try:
                with open(self.library_path) as f:
                    stored = json.load(f)
                for p_dict in stored:
                    p = PatternSignature(**p_dict)
                    self.patterns[p.pattern_id] = p
                self.logger.info("Loaded %d custom patterns", len(stored))
            except Exception as exc:
                self.logger.warning("Failed to load patterns: %s", exc)

    def save(self):
        """Persist patterns to disk."""
        self.library_path.parent.mkdir(parents=True, exist_ok=True)
        with open(self.library_path, "w") as f:
            json.dump([asdict(p) for p in self.patterns.values()], f, indent=2)

    def add_pattern(self, pattern: PatternSignature):
        """Add or update a pattern."""
        self.patterns[pattern.pattern_id] = pattern
        self.save()
        self.logger.info("Pattern added: %s (%s)", pattern.pattern_id, pattern.name)

    def remove_pattern(self, pattern_id: str) -> bool:
        """Remove a pattern by ID. Returns True if removed."""
        if pattern_id in self.patterns:
            del self.patterns[pattern_id]
            self.save()
            return True
        return False

    # ------------------------------------------------------------------
    # Scoring
    # ------------------------------------------------------------------

    def score_event(
        self,
        event_domains: set[str],
        event_observations: list,
        spatial_radius_km: float,
        duration_hours: float,
    ) -> list[dict]:
        """Score an event against all patterns.

        Returns sorted list of matches above minimum threshold (0.2).
        """
        results = []

        for pattern in self.patterns.values():
            score, details = self._compute_score(
                pattern, event_domains, event_observations,
                spatial_radius_km, duration_hours,
            )
            if score > 0.2:
                results.append({
                    "pattern_id": pattern.pattern_id,
                    "pattern_name": pattern.name,
                    "category": pattern.category,
                    "score": round(score, 4),
                    "details": details,
                })

        results.sort(key=lambda r: -r["score"])
        return results

    def _compute_score(
        self,
        pattern: PatternSignature,
        event_domains: set[str],
        observations: list,
        spatial_radius_km: float,
        duration_hours: float,
    ) -> tuple[float, dict]:
        """Compute multi-dimensional match score."""
        details = {}

        # 1. Domain coverage (40% weight)
        total_weight = sum(pattern.expected_domains.values())
        matched_weight = sum(
            w for d, w in pattern.expected_domains.items() if d in event_domains
        )
        domain_score = matched_weight / total_weight if total_weight > 0 else 0
        details["domain_coverage"] = round(domain_score, 3)

        # 2. Spatial fit (20% weight)
        if pattern.typical_radius_km > 0:
            ratio = spatial_radius_km / pattern.typical_radius_km
            spatial_score = max(0.0, 1.0 - abs(1.0 - ratio) * 0.5)
        else:
            spatial_score = 0.5
        details["spatial_fit"] = round(spatial_score, 3)

        # 3. Temporal fit (15% weight)
        if pattern.typical_duration_hours > 0:
            ratio = duration_hours / pattern.typical_duration_hours
            temporal_score = max(0.0, 1.0 - abs(1.0 - ratio) * 0.3)
        else:
            temporal_score = 0.5
        details["temporal_fit"] = round(temporal_score, 3)

        # 4. Signal thresholds (25% weight)
        threshold_score = self._check_thresholds(pattern, observations)
        details["threshold_score"] = round(threshold_score, 3)

        total = (
            0.40 * domain_score
            + 0.20 * spatial_score
            + 0.15 * temporal_score
            + 0.25 * threshold_score
        )

        return total, details

    def _check_thresholds(self, pattern: PatternSignature, observations: list) -> float:
        """Check signal-level thresholds."""
        thresholds = pattern.signal_thresholds
        if not thresholds:
            return 0.5

        checks_passed = 0
        checks_total = 0

        for obs in observations:
            if hasattr(obs, "signal_summary"):
                ss = obs.signal_summary or {}
            elif isinstance(obs, dict):
                ss = obs.get("signal_summary") or {}
            else:
                continue

            if isinstance(ss, str):
                try:
                    ss = json.loads(ss)
                except Exception:
                    ss = {}

            if "thermal_frp_min" in thresholds:
                checks_total += 1
                frp = ss.get("fire_radiative_power_MW", 0) or 0
                if frp >= thresholds["thermal_frp_min"]:
                    checks_passed += 1

            if "conflict_event_types" in thresholds:
                checks_total += 1
                event_type = str(ss.get("event_type", "")).lower()
                if any(et in event_type for et in thresholds["conflict_event_types"]):
                    checks_passed += 1

            if "min_degraded_aircraft" in thresholds:
                checks_total += 1
                degraded = ss.get("degraded_aircraft", 0) or 0
                if degraded >= thresholds["min_degraded_aircraft"]:
                    checks_passed += 1

        return checks_passed / checks_total if checks_total > 0 else 0.5

    # ------------------------------------------------------------------
    # Match statistics
    # ------------------------------------------------------------------

    def record_match(self, pattern_id: str, confidence: float, confirmed: bool = False):
        """Update match statistics for a pattern."""
        p = self.patterns.get(pattern_id)
        if not p:
            return
        p.times_matched += 1
        p.last_matched = datetime.now(timezone.utc).isoformat()
        n = p.times_matched
        p.avg_confidence_when_matched = (
            (n - 1) * p.avg_confidence_when_matched + confidence
        ) / n
        if confirmed:
            p.times_confirmed += 1
        self.save()

    # ------------------------------------------------------------------
    # API helpers
    # ------------------------------------------------------------------

    def get_all(self) -> list[dict]:
        """Get all patterns as dicts."""
        return [asdict(p) for p in self.patterns.values()]

    def get_pattern(self, pattern_id: str) -> dict | None:
        """Get a single pattern by ID."""
        p = self.patterns.get(pattern_id)
        return asdict(p) if p else None


# ---------------------------------------------------------------------------
# Singleton
# ---------------------------------------------------------------------------

_library: PatternLibrary | None = None


def get_pattern_library() -> PatternLibrary:
    """Get or create the singleton PatternLibrary."""
    global _library
    if _library is None:
        _library = PatternLibrary()
    return _library

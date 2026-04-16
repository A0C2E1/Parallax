"""Spatial proximity and temporal overlap rules.

These detect when observations from *different* sources coincide in space
and/or time — the strongest form of cross-domain corroboration.

Rules in this module:

* **SpatialProximityRule** — different sources within a configurable radius
  and time window.
* **TimingOverlapRule** — multiple source types report within a tight
  temporal window (regardless of location).
"""

from __future__ import annotations

from datetime import timedelta
from itertools import combinations

from services.rules_engine.engine import BaseRule, RuleContext, RuleMatch, RuleSeverity
from services.shared.geo_utils import haversine


# ======================================================================
# 1. Spatial proximity correlation
# ======================================================================


class SpatialProximityRule(BaseRule):
    """Fires when observations from different sources occur near each other.

    If ACLED reports a conflict event and FIRMS detects a thermal anomaly
    within 50 km and 24 h, that cross-domain coincidence is worth flagging.
    Smaller distances and tighter times yield higher confidence.
    """

    rule_id = "proximity_spatial"
    rule_name = "Spatial Proximity Correlation"
    description = "Observations from different sources within configurable radius"
    severity = RuleSeverity.INFO
    priority = 40

    def __init__(
        self,
        radius_km: float = 50.0,
        min_sources: int = 2,
        time_window_hours: float = 24.0,
    ):
        self.radius_km = radius_km
        self.min_sources = min_sources
        self.time_window_hours = time_window_hours

    def evaluate(self, context: RuleContext) -> list[RuleMatch]:
        # Collect observations with valid coordinates, keyed by source
        geo_obs: dict[str, list] = {}
        for source, obs_list in context.observations_by_source.items():
            valid = [o for o in obs_list if o.lat is not None and o.lon is not None]
            if valid:
                geo_obs[source] = valid

        if len(geo_obs) < self.min_sources:
            return []

        matches: list[RuleMatch] = []
        time_limit_s = self.time_window_hours * 3600

        for source_a, source_b in combinations(geo_obs.keys(), 2):
            obs_a = geo_obs[source_a]
            obs_b = geo_obs[source_b]

            # Iterate over the smaller list as the anchor
            if len(obs_a) > len(obs_b):
                obs_a, obs_b = obs_b, obs_a
                source_a, source_b = source_b, source_a

            for a in obs_a:
                nearby: list[tuple] = []  # (obs, dist_km, dt_s)

                for b in obs_b:
                    # Temporal check first (cheaper than haversine)
                    dt_s = abs(
                        (a.timestamp_start - b.timestamp_start).total_seconds()
                    )
                    if dt_s > time_limit_s:
                        continue

                    dist_km = haversine(a.lat, a.lon, b.lat, b.lon)
                    if dist_km <= self.radius_km:
                        nearby.append((b, dist_km, dt_s))

                if not nearby:
                    continue

                group = [a] + [nb[0] for nb in nearby]
                closest_dist = min(d for _, d, _ in nearby)
                closest_dt = min(t for _, _, t in nearby)

                # Confidence: distance factor + time factor
                dist_factor = max(0.0, 1.0 - closest_dist / self.radius_km)
                time_factor = max(0.0, 1.0 - closest_dt / time_limit_s)
                confidence = 0.3 + 0.4 * dist_factor + 0.3 * time_factor

                centroid_lat, centroid_lon = self._compute_centroid(group)
                t_start, t_end = self._compute_time_window(group)

                severity = (
                    RuleSeverity.WARNING if len(group) >= 3 else self.severity
                )

                matches.append(
                    RuleMatch(
                        rule_id=self.rule_id,
                        rule_name=self.rule_name,
                        severity=severity,
                        confidence=round(confidence, 3),
                        matched_observations=group,
                        explanation=(
                            f"{source_a} and {source_b} observations within "
                            f"{closest_dist:.1f} km and "
                            f"{closest_dt / 3600:.1f} h of each other "
                            f"near ({centroid_lat:.2f}, {centroid_lon:.2f})"
                        ),
                        explanation_detail={
                            "rule": self.rule_id,
                            "source_a": source_a,
                            "source_b": source_b,
                            "distance_km": round(closest_dist, 2),
                            "time_delta_hours": round(closest_dt / 3600, 2),
                            "radius_threshold_km": self.radius_km,
                            "time_window_hours": self.time_window_hours,
                            "group_size": len(group),
                        },
                        event_type="spatial_proximity_correlation",
                        center_lat=centroid_lat,
                        center_lon=centroid_lon,
                        time_window_start=t_start,
                        time_window_end=t_end,
                    )
                )

        return _deduplicate_matches(matches)


# ======================================================================
# 2. Temporal coincidence
# ======================================================================


class TimingOverlapRule(BaseRule):
    """Fires when observations from many source types coincide in time.

    Temporal coincidence across independent sources is a strong signal
    even without geographic proximity. Tighter time windows and more
    source types yield higher confidence and severity.
    """

    rule_id = "timing_overlap"
    rule_name = "Temporal Coincidence"
    description = (
        "Multiple source types report observations within a tight time window"
    )
    severity = RuleSeverity.INFO
    priority = 35

    def __init__(
        self,
        window_seconds: float = 300.0,
        min_sources: int = 3,
    ):
        self.window_seconds = window_seconds
        self.min_sources = min_sources

    def evaluate(self, context: RuleContext) -> list[RuleMatch]:
        # Collect and sort all timestamped observations
        all_obs = [
            o for o in context.current_observations if o.timestamp_start
        ]
        if len(all_obs) < self.min_sources:
            return []

        all_obs.sort(key=lambda o: o.timestamp_start)

        matches: list[RuleMatch] = []
        window_td = timedelta(seconds=self.window_seconds)
        i = 0

        while i < len(all_obs):
            window_start = all_obs[i].timestamp_start
            window_end = window_start + window_td

            # Collect everything within the window
            window_obs: list = []
            j = i
            while j < len(all_obs) and all_obs[j].timestamp_start <= window_end:
                window_obs.append(all_obs[j])
                j += 1

            # Distinct source types
            source_types: set[str] = set()
            for o in window_obs:
                st = (
                    o.source_type
                    if isinstance(o.source_type, str)
                    else o.source_type.value
                )
                source_types.add(st)

            if len(source_types) >= self.min_sources:
                actual_span_s = (
                    window_obs[-1].timestamp_start
                    - window_obs[0].timestamp_start
                ).total_seconds()

                # Confidence: base + source-count bonus + tightness bonus
                confidence = min(0.4 + 0.15 * len(source_types), 0.95)
                if actual_span_s < self.window_seconds * 0.2:
                    confidence = min(confidence + 0.1, 0.95)

                severity = (
                    RuleSeverity.CRITICAL
                    if len(source_types) >= 4
                    else (
                        RuleSeverity.WARNING
                        if len(source_types) >= 3
                        else self.severity
                    )
                )

                centroid_lat, centroid_lon = self._compute_centroid(window_obs)

                matches.append(
                    RuleMatch(
                        rule_id=self.rule_id,
                        rule_name=self.rule_name,
                        severity=severity,
                        confidence=round(confidence, 3),
                        matched_observations=window_obs,
                        explanation=(
                            f"{len(source_types)} independent source types "
                            f"({', '.join(sorted(source_types))}) "
                            f"reported within {actual_span_s:.0f} s window"
                        ),
                        explanation_detail={
                            "rule": self.rule_id,
                            "source_types": sorted(source_types),
                            "source_count": len(source_types),
                            "observation_count": len(window_obs),
                            "window_seconds": self.window_seconds,
                            "actual_span_seconds": round(actual_span_s, 1),
                        },
                        event_type="temporal_coincidence",
                        center_lat=centroid_lat,
                        center_lon=centroid_lon,
                        time_window_start=window_obs[0].timestamp_start,
                        time_window_end=window_obs[-1].timestamp_start,
                    )
                )

                # Skip past this window to avoid duplicate clusters
                i = j
            else:
                i += 1

        return matches


# ======================================================================
# Deduplication helper
# ======================================================================


def _deduplicate_matches(matches: list[RuleMatch]) -> list[RuleMatch]:
    """Remove overlapping matches, keeping the highest-confidence one.

    Two matches overlap if > 50 % of their observation sets coincide.
    """
    if len(matches) <= 1:
        return matches

    matches.sort(key=lambda m: -m.confidence)

    kept: list[RuleMatch] = []
    used_keys: set = set()

    for match in matches:
        obs_keys = set()
        for o in match.matched_observations:
            key = (
                getattr(o, "observation_id", None) or id(o),
                o.timestamp_start,
            )
            obs_keys.add(key)

        overlap = (
            len(obs_keys & used_keys) / len(obs_keys) if obs_keys else 0.0
        )
        if overlap < 0.5:
            kept.append(match)
            used_keys.update(obs_keys)

    return kept

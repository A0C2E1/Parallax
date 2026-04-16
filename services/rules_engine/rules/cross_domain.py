"""Cross-domain correlation rules — highest-value detections.

These rules detect patterns that span independent data domains. A conflict
event corroborated by a satellite thermal detection is qualitatively different
from a single-source report — it carries the weight of independent confirmation.

Rules in this module:

* **ConflictThermalCorrelation** — ACLED/GDELT + FIRMS (FLASH tier)
* **ConflictFlightAnomaly** — conflict + unusual ADS-B activity (PRIORITY)
* **TripleDomainCorrelation** — 3+ domains converging (FLASH, highest priority)
"""

from __future__ import annotations

from services.rules_engine.engine import BaseRule, RuleContext, RuleMatch, RuleSeverity
from services.shared.geo_utils import haversine


# ======================================================================
# 1. Conflict + Thermal (ACLED/GDELT × FIRMS)
# ======================================================================


class ConflictThermalCorrelation(BaseRule):
    """FLASH-tier: conflict event corroborated by satellite thermal detection.

    This is the signature pattern for airstrikes, missile impacts, and large
    explosions. Confidence starts at 0.70 for any cross-domain match and
    is boosted by spatial proximity, temporal tightness, high FRP, and
    multiple thermal detections.
    """

    rule_id = "cross_domain_conflict_thermal"
    rule_name = "Conflict + Thermal Correlation"
    description = (
        "Conflict event corroborated by satellite thermal detection in same area"
    )
    severity = RuleSeverity.CRITICAL
    priority = 5

    def __init__(
        self,
        radius_km: float = 30.0,
        time_window_hours: float = 6.0,
    ):
        self.radius_km = radius_km
        self.time_window_hours = time_window_hours

    def evaluate(self, context: RuleContext) -> list[RuleMatch]:
        conflict_obs = _geo_filter(
            context.observations_by_source.get("api_acled", [])
            + context.observations_by_source.get("api_gdelt", [])
        )
        thermal_obs = _geo_filter(
            context.observations_by_source.get("api_firms", [])
        )

        if not conflict_obs or not thermal_obs:
            return []

        matches: list[RuleMatch] = []
        time_limit_s = self.time_window_hours * 3600

        for conflict in conflict_obs:
            correlated: list[tuple] = []  # (obs, dist_km, dt_h)

            for thermal in thermal_obs:
                dt_s = abs(
                    (conflict.timestamp_start - thermal.timestamp_start).total_seconds()
                )
                if dt_s > time_limit_s:
                    continue

                dist = haversine(
                    conflict.lat, conflict.lon, thermal.lat, thermal.lon
                )
                if dist <= self.radius_km:
                    correlated.append((thermal, dist, dt_s / 3600))

            if not correlated:
                continue

            all_obs = [conflict] + [t for t, _, _ in correlated]
            closest_dist = min(d for _, d, _ in correlated)
            closest_time = min(t for _, _, t in correlated)

            max_frp = 0.0
            for t, _, _ in correlated:
                frp = (t.signal_summary or {}).get("fire_radiative_power_MW", 0)
                try:
                    frp = float(frp)
                except (TypeError, ValueError):
                    frp = 0.0
                max_frp = max(max_frp, frp)

            # Confidence build-up
            confidence = 0.70
            confidence += 0.10 * (1.0 - closest_dist / self.radius_km)
            confidence += 0.05 * (1.0 - closest_time / self.time_window_hours)
            if max_frp > 100:
                confidence += 0.05
            if len(correlated) > 1:
                confidence += 0.05
            confidence = min(round(confidence, 3), 0.95)

            summary = conflict.signal_summary or {}
            conflict_type = summary.get("event_type", "unknown")
            country = summary.get("country", "unknown")

            centroid_lat, centroid_lon = self._compute_centroid(all_obs)
            t_start, t_end = self._compute_time_window(all_obs)

            matches.append(
                RuleMatch(
                    rule_id=self.rule_id,
                    rule_name=self.rule_name,
                    severity=RuleSeverity.CRITICAL,
                    confidence=confidence,
                    matched_observations=all_obs,
                    explanation=(
                        f"Conflict event ({conflict_type}) in {country} corroborated "
                        f"by {len(correlated)} FIRMS thermal detection(s) within "
                        f"{closest_dist:.1f} km and {closest_time:.1f} h. "
                        f"Max FRP: {max_frp:.0f} MW."
                    ),
                    explanation_detail={
                        "rule": self.rule_id,
                        "conflict_source": (
                            conflict.source_type
                            if isinstance(conflict.source_type, str)
                            else conflict.source_type.value
                        ),
                        "conflict_event_type": conflict_type,
                        "thermal_count": len(correlated),
                        "closest_distance_km": round(closest_dist, 2),
                        "closest_time_hours": round(closest_time, 2),
                        "max_frp_MW": round(max_frp, 1),
                        "radius_threshold_km": self.radius_km,
                        "time_window_hours": self.time_window_hours,
                        "country": country,
                    },
                    event_type="conflict_thermal_correlation",
                    center_lat=centroid_lat,
                    center_lon=centroid_lon,
                    time_window_start=t_start,
                    time_window_end=t_end,
                )
            )

        return matches


# ======================================================================
# 2. Conflict + Flight anomaly (ACLED/GDELT × ADS-B)
# ======================================================================

# Common military / government callsign prefixes
_MIL_CALLSIGN_PREFIXES = frozenset({
    "RCH", "DUKE", "EVAC", "NATO", "FORTE", "JAKE", "REACH",
    "HOMER", "TOPCAT", "ETHEL", "LAGR", "VIPER", "HAVOC",
})


class ConflictFlightAnomaly(BaseRule):
    """Conflict event coinciding with unusual flight activity.

    Looks for military callsign patterns, high-altitude tracks, or
    dense traffic near a reported conflict zone.
    """

    rule_id = "cross_domain_conflict_flight"
    rule_name = "Conflict + Flight Anomaly"
    description = "Conflict event with unusual flight activity in the region"
    severity = RuleSeverity.WARNING
    priority = 15

    def __init__(
        self,
        radius_km: float = 100.0,
        time_window_hours: float = 12.0,
    ):
        self.radius_km = radius_km
        self.time_window_hours = time_window_hours

    def evaluate(self, context: RuleContext) -> list[RuleMatch]:
        conflict_obs = _geo_filter(
            context.observations_by_source.get("api_acled", [])
            + context.observations_by_source.get("api_gdelt", [])
        )
        flight_obs = _geo_filter(
            context.observations_by_source.get("api_adsb", [])
        )

        if not conflict_obs or not flight_obs:
            return []

        matches: list[RuleMatch] = []
        time_limit_s = self.time_window_hours * 3600

        for conflict in conflict_obs:
            nearby: list[tuple] = []

            for flight in flight_obs:
                dt_s = abs(
                    (conflict.timestamp_start - flight.timestamp_start).total_seconds()
                )
                if dt_s > time_limit_s:
                    continue

                dist = haversine(
                    conflict.lat, conflict.lon, flight.lat, flight.lon
                )
                if dist <= self.radius_km:
                    nearby.append((flight, dist))

            if not nearby:
                continue

            # Score military indicators
            mil_indicators = 0
            for flight, _ in nearby:
                summary = flight.signal_summary or {}
                callsign = str(summary.get("callsign", "")).upper()
                if any(callsign.startswith(p) for p in _MIL_CALLSIGN_PREFIXES):
                    mil_indicators += 1
                altitude = flight.altitude_m or 0
                if altitude > 10_000:
                    mil_indicators += 1

            # Need at least some signal (military indicator or lots of traffic)
            if mil_indicators == 0 and len(nearby) < 5:
                continue

            confidence = min(0.4 + 0.1 * min(mil_indicators, 4), 0.85)

            all_obs = [conflict] + [f for f, _ in nearby[:5]]
            centroid_lat, centroid_lon = self._compute_centroid(all_obs)
            t_start, t_end = self._compute_time_window(all_obs)

            matches.append(
                RuleMatch(
                    rule_id=self.rule_id,
                    rule_name=self.rule_name,
                    severity=self.severity,
                    confidence=round(confidence, 3),
                    matched_observations=all_obs,
                    explanation=(
                        f"Conflict event with {len(nearby)} flights within "
                        f"{self.radius_km} km, {mil_indicators} military indicator(s)"
                    ),
                    explanation_detail={
                        "rule": self.rule_id,
                        "nearby_flight_count": len(nearby),
                        "military_indicators": mil_indicators,
                        "radius_km": self.radius_km,
                        "time_window_hours": self.time_window_hours,
                    },
                    event_type="conflict_flight_anomaly",
                    center_lat=centroid_lat,
                    center_lon=centroid_lon,
                    time_window_start=t_start,
                    time_window_end=t_end,
                )
            )

        return matches


# ======================================================================
# 3. Triple-domain correlation (any 3+ domains)
# ======================================================================

_DOMAIN_MAP: dict[str, str] = {
    "api_acled": "conflict",
    "api_gdelt": "conflict",
    "api_firms": "thermal",
    "api_adsb": "flight",
    "api_ais": "maritime",
    "api_radiation": "radiation",
    "api_gps_jamming": "electronic_warfare",
    "api_noaa": "environmental",
}


class TripleDomainCorrelation(BaseRule):
    """FLASH-tier: three or more independent domains converge.

    The highest-confidence rule in the system. When conflict data, thermal
    detection, *and* a third domain (flight, maritime, radiation, GPS
    jamming) all point to the same region and time window, the probability
    of a genuine significant event is very high.
    """

    rule_id = "cross_domain_triple"
    rule_name = "Triple-Domain Correlation"
    description = (
        "Three or more independent data domains corroborate in same region/time"
    )
    severity = RuleSeverity.CRITICAL
    priority = 1  # Absolute highest priority

    def __init__(
        self,
        radius_km: float = 75.0,
        time_window_hours: float = 12.0,
    ):
        self.radius_km = radius_km
        self.time_window_hours = time_window_hours

    def evaluate(self, context: RuleContext) -> list[RuleMatch]:
        # Group observations by domain
        domain_obs: dict[str, list] = {}
        for source_type, obs_list in context.observations_by_source.items():
            domain = _DOMAIN_MAP.get(source_type)
            if domain is None:
                continue
            valid = _geo_filter(obs_list)
            if valid:
                domain_obs.setdefault(domain, []).extend(valid)

        if len(domain_obs) < 3:
            return []

        # Use the smallest domain as anchor to reduce search space
        anchor_domain = min(domain_obs, key=lambda d: len(domain_obs[d]))
        other_domains = {
            d: obs for d, obs in domain_obs.items() if d != anchor_domain
        }

        matches: list[RuleMatch] = []
        time_limit_s = self.time_window_hours * 3600

        for anchor in domain_obs[anchor_domain]:
            correlated: dict[str, list] = {anchor_domain: [anchor]}

            for domain, obs_list in other_domains.items():
                for obs in obs_list:
                    dt_s = abs(
                        (anchor.timestamp_start - obs.timestamp_start).total_seconds()
                    )
                    if dt_s > time_limit_s:
                        continue

                    dist = haversine(
                        anchor.lat, anchor.lon, obs.lat, obs.lon
                    )
                    if dist <= self.radius_km:
                        correlated.setdefault(domain, []).append(obs)
                        break  # one match per domain is sufficient

            if len(correlated) < 3:
                continue

            all_obs: list = []
            for obs_list in correlated.values():
                all_obs.extend(obs_list)

            domain_count = len(correlated)
            confidence = min(0.75 + 0.05 * (domain_count - 3), 0.95)

            centroid_lat, centroid_lon = self._compute_centroid(all_obs)
            t_start, t_end = self._compute_time_window(all_obs)
            domain_names = sorted(correlated.keys())

            matches.append(
                RuleMatch(
                    rule_id=self.rule_id,
                    rule_name=self.rule_name,
                    severity=RuleSeverity.CRITICAL,
                    confidence=round(confidence, 3),
                    matched_observations=all_obs,
                    explanation=(
                        f"Triple-domain correlation: "
                        f"{', '.join(domain_names)} ({domain_count} domains) "
                        f"converge within {self.radius_km} km "
                        f"and {self.time_window_hours} h"
                    ),
                    explanation_detail={
                        "rule": self.rule_id,
                        "domains": domain_names,
                        "domain_count": domain_count,
                        "observation_count": len(all_obs),
                        "radius_km": self.radius_km,
                        "time_window_hours": self.time_window_hours,
                    },
                    event_type="triple_domain_correlation",
                    center_lat=centroid_lat,
                    center_lon=centroid_lon,
                    time_window_start=t_start,
                    time_window_end=t_end,
                )
            )

        return matches


# ======================================================================
# Shared helper
# ======================================================================


def _geo_filter(observations: list) -> list:
    """Return only observations with valid lat/lon."""
    return [o for o in observations if o.lat is not None and o.lon is not None]

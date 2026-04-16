"""Source agreement scoring rule.

Implements the core multi-source intelligence principle: events
corroborated by more independent sources deserve higher confidence.

Algorithm:

1. Spatially cluster geo-tagged observations into grid cells (radius
   converted to degrees).
2. Within each cell, filter by a configurable time window.
3. Count distinct *source types* and *domains*.
4. Clusters with ≥ ``min_sources`` source types across ≥ ``min_domains``
   domains produce a match, with confidence and severity scaling upward
   as agreement strengthens.
"""

from __future__ import annotations

from collections import defaultdict
from datetime import timedelta

from services.rules_engine.engine import BaseRule, RuleContext, RuleMatch, RuleSeverity

# ---------------------------------------------------------------------------
# Domain mapping (source_type → analytical domain)
# ---------------------------------------------------------------------------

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
    "api_gps_jamming": "ew",
    "wifi_csi": "rf_local",
    "rf_flipper": "rf_local",
    "sdr_hackrf": "sdr",
    "sdr_kraken": "sdr",
    "api_external": "other",
}


class SourceAgreementRule(BaseRule):
    """Score observation clusters by independent source agreement.

    This is the meta-rule that captures the fundamental insight of
    multi-source intelligence: independent sources agreeing on the same
    event is strong evidence, regardless of whether any single source
    exceeds a threshold.
    """

    rule_id = "agreement_multi_source"
    rule_name = "Multi-Source Agreement"
    description = (
        "Multiple independent sources corroborate activity in the same region"
    )
    severity = RuleSeverity.INFO
    priority = 25

    def __init__(
        self,
        radius_km: float = 50.0,
        time_window_hours: float = 24.0,
        min_sources: int = 3,
        min_domains: int = 2,
    ):
        self.radius_km = radius_km
        self.time_window_hours = time_window_hours
        self.min_sources = min_sources
        self.min_domains = min_domains

    # ------------------------------------------------------------------
    # Evaluation
    # ------------------------------------------------------------------

    def evaluate(self, context: RuleContext) -> list[RuleMatch]:
        geo_obs = [
            o
            for o in context.current_observations
            if o.lat is not None and o.lon is not None
        ]

        if len(geo_obs) < self.min_sources:
            return []

        clusters = self._cluster_observations(geo_obs)
        matches: list[RuleMatch] = []

        for cluster_obs in clusters.values():
            match = self._score_cluster(cluster_obs)
            if match is not None:
                matches.append(match)

        return matches

    # ------------------------------------------------------------------
    # Cluster scoring
    # ------------------------------------------------------------------

    def _score_cluster(self, cluster_obs: list) -> RuleMatch | None:
        """Evaluate a single spatial cluster and return a match (or None)."""

        # Collect distinct source types and domains
        source_types: set[str] = set()
        domains: set[str] = set()

        for obs in cluster_obs:
            st = (
                obs.source_type
                if isinstance(obs.source_type, str)
                else obs.source_type.value
            )
            source_types.add(st)
            domains.add(_DOMAIN_MAP.get(st, "other"))

        if (
            len(source_types) < self.min_sources
            or len(domains) < self.min_domains
        ):
            return None

        # ---- Confidence build-up ----
        # Base 0.40 for any qualifying cluster
        # +0.15 per extra source type (up to +0.40)
        # +0.10 per extra domain        (up to +0.30)
        # +0.10 × average raw confidence
        source_factor = min(
            (len(source_types) - self.min_sources + 1) * 0.15, 0.40
        )
        domain_factor = min(
            (len(domains) - self.min_domains + 1) * 0.10, 0.30
        )

        raw_confs = [
            o.confidence_raw
            for o in cluster_obs
            if o.confidence_raw is not None
        ]
        avg_raw = sum(raw_confs) / len(raw_confs) if raw_confs else 0.5

        confidence = 0.40 + source_factor + domain_factor + 0.10 * avg_raw
        confidence = min(round(confidence, 3), 0.95)

        # ---- Severity ----
        if len(domains) >= 3 and len(source_types) >= 4:
            severity = RuleSeverity.CRITICAL
        elif len(domains) >= 2 and len(source_types) >= 3:
            severity = RuleSeverity.WARNING
        else:
            severity = self.severity

        centroid_lat, centroid_lon = self._compute_centroid(cluster_obs)
        t_start, t_end = self._compute_time_window(cluster_obs)

        return RuleMatch(
            rule_id=self.rule_id,
            rule_name=self.rule_name,
            severity=severity,
            confidence=confidence,
            matched_observations=cluster_obs[:15],
            explanation=(
                f"Multi-source agreement: {len(source_types)} source types "
                f"across {len(domains)} domains "
                f"({', '.join(sorted(domains))}) "
                f"corroborate activity near "
                f"({centroid_lat:.2f}, {centroid_lon:.2f}). "
                f"Total observations: {len(cluster_obs)}."
            ),
            explanation_detail={
                "rule": self.rule_id,
                "source_types": sorted(source_types),
                "domains": sorted(domains),
                "source_count": len(source_types),
                "domain_count": len(domains),
                "observation_count": len(cluster_obs),
                "avg_raw_confidence": round(avg_raw, 3),
                "radius_km": self.radius_km,
                "time_window_hours": self.time_window_hours,
            },
            event_type="multi_source_agreement",
            center_lat=centroid_lat,
            center_lon=centroid_lon,
            time_window_start=t_start,
            time_window_end=t_end,
        )

    # ------------------------------------------------------------------
    # Spatial clustering
    # ------------------------------------------------------------------

    def _cluster_observations(self, observations: list) -> dict[str, list]:
        """Grid-based spatial clustering with time-window filtering.

        Converts ``radius_km`` to an approximate grid size in degrees
        (1° latitude ≈ 111 km) and bins observations by snapped lat/lon.
        Clusters that are too small or span too much time are dropped.
        """
        grid_deg = self.radius_km / 111.0
        time_window = timedelta(hours=self.time_window_hours)

        cells: dict[str, list] = defaultdict(list)

        for obs in observations:
            cell_lat = round(obs.lat / grid_deg) * grid_deg
            cell_lon = round(obs.lon / grid_deg) * grid_deg
            key = f"{cell_lat:.2f},{cell_lon:.2f}"
            cells[key].append(obs)

        # Filter: require minimum count and time-window constraint
        result: dict[str, list] = {}

        for key, obs_list in cells.items():
            if len(obs_list) < self.min_sources:
                continue

            times = sorted(
                o.timestamp_start for o in obs_list if o.timestamp_start
            )
            if not times:
                continue

            # If all observations fit in the time window, keep the cluster
            if times[-1] - times[0] <= time_window:
                result[key] = obs_list
                continue

            # Otherwise take the densest window via a sliding approach
            best = self._densest_window(obs_list, time_window)
            if best and len(best) >= self.min_sources:
                result[key] = best

        return result

    @staticmethod
    def _densest_window(
        obs_list: list, window: timedelta
    ) -> list:
        """Return the sub-list with the most observations within *window*.

        Uses a two-pointer sliding-window over timestamp-sorted observations.
        """
        sorted_obs = sorted(
            (o for o in obs_list if o.timestamp_start), key=lambda o: o.timestamp_start
        )
        if not sorted_obs:
            return []

        best_start = 0
        best_end = 0
        left = 0

        for right in range(len(sorted_obs)):
            while (
                sorted_obs[right].timestamp_start
                - sorted_obs[left].timestamp_start
            ) > window:
                left += 1

            if (right - left) > (best_end - best_start):
                best_start = left
                best_end = right

        return sorted_obs[best_start : best_end + 1]

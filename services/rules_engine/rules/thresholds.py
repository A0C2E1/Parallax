"""Threshold-based trigger rules.

The simplest rule category: fire when a single observation (or a count of
observations) exceeds a deterministic threshold. No cross-source correlation
— that lives in the spatial/temporal correlation rules.

Rules in this module:

* **FRPExtremeRule** — extreme Fire Radiative Power from FIRMS
* **ConflictFatalityRule** — high-fatality ACLED events
* **ObservationRateSpike** — sudden observation frequency increase
* **HighConfidenceCluster** — many high-confidence hits from one source
"""

from __future__ import annotations

from services.rules_engine.engine import BaseRule, RuleContext, RuleMatch, RuleSeverity


# ======================================================================
# 1. Extreme thermal intensity (FIRMS FRP)
# ======================================================================


class FRPExtremeRule(BaseRule):
    """Fires when a FIRMS detection has very high Fire Radiative Power.

    FRP > 500 MW indicates a large industrial fire, explosion, or intense
    conflict event. FRP > 1 000 MW is exceptional and is escalated to FLASH.
    """

    rule_id = "threshold_frp_extreme"
    rule_name = "Extreme Thermal Intensity"
    description = "FIRMS detection with Fire Radiative Power exceeding threshold"
    severity = RuleSeverity.WARNING
    priority = 10

    def __init__(
        self,
        frp_threshold_mw: float = 500.0,
        flash_threshold_mw: float = 1000.0,
    ):
        self.frp_threshold = frp_threshold_mw
        self.flash_threshold = flash_threshold_mw

    def evaluate(self, context: RuleContext) -> list[RuleMatch]:
        matches: list[RuleMatch] = []
        firms_obs = context.observations_by_source.get("api_firms", [])

        for obs in firms_obs:
            summary = obs.signal_summary or {}
            frp = summary.get("fire_radiative_power_MW")
            if frp is None:
                continue

            try:
                frp = float(frp)
            except (TypeError, ValueError):
                continue

            if frp < self.frp_threshold:
                continue

            if frp >= self.flash_threshold:
                severity = RuleSeverity.CRITICAL
                label = "exceptional"
            else:
                severity = self.severity
                label = "extreme"

            confidence = min(0.5 + frp / 2000.0, 0.95)

            matches.append(
                RuleMatch(
                    rule_id=self.rule_id,
                    rule_name=self.rule_name,
                    severity=severity,
                    confidence=round(confidence, 3),
                    matched_observations=[obs],
                    explanation=(
                        f"FIRMS thermal detection with {label} FRP of {frp:.0f} MW "
                        f"(threshold: {self.frp_threshold:.0f} MW) "
                        f"at ({obs.lat:.4f}, {obs.lon:.4f})"
                    ),
                    explanation_detail={
                        "rule": self.rule_id,
                        "fire_radiative_power_MW": frp,
                        "threshold_MW": self.frp_threshold,
                        "flash_threshold_MW": self.flash_threshold,
                        "satellite": summary.get("satellite", "unknown"),
                        "instrument": summary.get("instrument", "unknown"),
                        "confidence_str": summary.get("confidence", "unknown"),
                        "daynight": summary.get("daynight", ""),
                    },
                    event_type="thermal_anomaly_extreme",
                    center_lat=obs.lat,
                    center_lon=obs.lon,
                    time_window_start=obs.timestamp_start,
                    time_window_end=obs.timestamp_end or obs.timestamp_start,
                )
            )

        return matches


# ======================================================================
# 2. High-fatality conflict events (ACLED)
# ======================================================================


class ConflictFatalityRule(BaseRule):
    """Fires when an ACLED conflict event reports fatalities above threshold.

    High-fatality events warrant cross-domain investigation. ≥ 50 fatalities
    escalate to FLASH tier.
    """

    rule_id = "threshold_conflict_fatalities"
    rule_name = "High-Fatality Conflict Event"
    description = "ACLED conflict event with fatalities exceeding threshold"
    severity = RuleSeverity.WARNING
    priority = 10

    def __init__(
        self,
        fatality_threshold: int = 10,
        flash_threshold: int = 50,
    ):
        self.fatality_threshold = fatality_threshold
        self.flash_threshold = flash_threshold

    def evaluate(self, context: RuleContext) -> list[RuleMatch]:
        matches: list[RuleMatch] = []
        acled_obs = context.observations_by_source.get("api_acled", [])

        for obs in acled_obs:
            summary = obs.signal_summary or {}
            fatalities = summary.get("fatalities", 0)

            try:
                fatalities = int(fatalities)
            except (TypeError, ValueError):
                continue

            if fatalities < self.fatality_threshold:
                continue

            severity = (
                RuleSeverity.CRITICAL
                if fatalities >= self.flash_threshold
                else self.severity
            )
            confidence = min(0.6 + fatalities / 200.0, 0.95)

            event_type_raw = summary.get("event_type", "unknown")
            location = summary.get("location", "unknown")
            country = summary.get("country", "")

            matches.append(
                RuleMatch(
                    rule_id=self.rule_id,
                    rule_name=self.rule_name,
                    severity=severity,
                    confidence=round(confidence, 3),
                    matched_observations=[obs],
                    explanation=(
                        f"ACLED conflict event with {fatalities} fatalities "
                        f"({event_type_raw}) at {location}"
                        f"{', ' + country if country else ''}"
                    ),
                    explanation_detail={
                        "rule": self.rule_id,
                        "fatalities": fatalities,
                        "threshold": self.fatality_threshold,
                        "flash_threshold": self.flash_threshold,
                        "event_type": event_type_raw,
                        "sub_event_type": summary.get("sub_event_type", ""),
                        "country": country,
                        "actor1": summary.get("actor1", ""),
                        "actor2": summary.get("actor2", ""),
                    },
                    event_type="conflict_high_fatality",
                    center_lat=obs.lat,
                    center_lon=obs.lon,
                    time_window_start=obs.timestamp_start,
                    time_window_end=obs.timestamp_end or obs.timestamp_start,
                )
            )

        return matches


# ======================================================================
# 3. Observation rate spike (any source)
# ======================================================================


class ObservationRateSpike(BaseRule):
    """Fires when observation frequency from a source spikes above baseline.

    Maintains a rolling average over the last *N* sweeps. A spike > 3×
    baseline may indicate an emerging event, mass-casualty incident, or
    data-quality issue worth investigating.
    """

    rule_id = "threshold_rate_spike"
    rule_name = "Observation Rate Spike"
    description = "Sudden increase in observation frequency from a source type"
    severity = RuleSeverity.INFO
    priority = 30

    def __init__(
        self,
        spike_multiplier: float = 3.0,
        min_count: int = 10,
        baseline_window: int = 10,
    ):
        self.spike_multiplier = spike_multiplier
        self.min_count = min_count
        self._baseline_window = baseline_window
        self._baselines: dict[str, list[int]] = {}

    def update_baseline(self, source_type: str, count: int) -> None:
        """Update the rolling baseline after each sweep."""
        history = self._baselines.setdefault(source_type, [])
        history.append(count)
        if len(history) > self._baseline_window:
            self._baselines[source_type] = history[-self._baseline_window :]

    def _get_baseline(self, source_type: str) -> float:
        history = self._baselines.get(source_type, [])
        return sum(history) / len(history) if history else 0.0

    def evaluate(self, context: RuleContext) -> list[RuleMatch]:
        matches: list[RuleMatch] = []

        for source_type, obs_list in context.observations_by_source.items():
            current = len(obs_list)
            baseline = self._get_baseline(source_type)

            # Always update baseline for next sweep
            self.update_baseline(source_type, current)

            if baseline < self.min_count:
                continue

            if current < baseline * self.spike_multiplier:
                continue

            ratio = current / baseline if baseline > 0 else float("inf")
            confidence = min(0.3 + (ratio - self.spike_multiplier) * 0.1, 0.8)

            matches.append(
                RuleMatch(
                    rule_id=self.rule_id,
                    rule_name=self.rule_name,
                    severity=(
                        RuleSeverity.WARNING if ratio > 5 else self.severity
                    ),
                    confidence=round(confidence, 3),
                    matched_observations=obs_list[:5],
                    explanation=(
                        f"Observation rate spike for {source_type}: "
                        f"{current} observations vs baseline {baseline:.0f} "
                        f"({ratio:.1f}× increase)"
                    ),
                    explanation_detail={
                        "rule": self.rule_id,
                        "source_type": source_type,
                        "current_count": current,
                        "baseline_count": round(baseline, 1),
                        "spike_ratio": round(ratio, 2),
                        "multiplier_threshold": self.spike_multiplier,
                    },
                    event_type="observation_rate_spike",
                    center_lat=None,
                    center_lon=None,
                )
            )

        return matches


# ======================================================================
# 4. High-confidence observation cluster
# ======================================================================


class HighConfidenceCluster(BaseRule):
    """Fires when many high-confidence observations cluster from one source.

    Multiple hits with confidence ≥ 0.8 in a single sweep suggest a real
    signal, not noise. Escalates to PRIORITY if > 10 observations.
    """

    rule_id = "threshold_confidence_cluster"
    rule_name = "High-Confidence Observation Cluster"
    description = (
        "Multiple high-confidence observations from a single source in one sweep"
    )
    severity = RuleSeverity.INFO
    priority = 20

    def __init__(
        self,
        confidence_threshold: float = 0.8,
        min_cluster_size: int = 5,
    ):
        self.confidence_threshold = confidence_threshold
        self.min_cluster_size = min_cluster_size

    def evaluate(self, context: RuleContext) -> list[RuleMatch]:
        matches: list[RuleMatch] = []

        for source_type, obs_list in context.observations_by_source.items():
            high_conf = [
                o
                for o in obs_list
                if (o.confidence_raw or 0) >= self.confidence_threshold
            ]

            if len(high_conf) < self.min_cluster_size:
                continue

            centroid_lat, centroid_lon = self._compute_centroid(high_conf)
            avg_conf = sum(o.confidence_raw for o in high_conf) / len(high_conf)

            matches.append(
                RuleMatch(
                    rule_id=self.rule_id,
                    rule_name=self.rule_name,
                    severity=(
                        RuleSeverity.WARNING
                        if len(high_conf) > 10
                        else self.severity
                    ),
                    confidence=round(avg_conf, 3),
                    matched_observations=high_conf[:10],
                    explanation=(
                        f"{len(high_conf)} high-confidence observations "
                        f"(≥{self.confidence_threshold}) from {source_type} "
                        f"in this sweep (avg confidence: {avg_conf:.2f})"
                    ),
                    explanation_detail={
                        "rule": self.rule_id,
                        "source_type": source_type,
                        "cluster_size": len(high_conf),
                        "confidence_threshold": self.confidence_threshold,
                        "avg_confidence": round(avg_conf, 3),
                        "min_cluster_size": self.min_cluster_size,
                    },
                    event_type="high_confidence_cluster",
                    center_lat=centroid_lat,
                    center_lon=centroid_lon,
                )
            )

        return matches

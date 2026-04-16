"""Bayesian confidence fusion for multi-source evidence combination.

When multiple independent sources report observations near the same event
we compute a unified posterior confidence that properly accounts for:

* Each source's reliability (true-positive rate).
* Each source's false-positive rate.
* The observation's own raw confidence.
* Domain diversity (different sensor modalities give stronger evidence).

The engine performs sequential Bayesian updates:

.. math::

    P(E \\mid o_1, \\dots, o_n) = \\text{update}(P(E), o_1, o_2, \\dots)

where each update applies:

.. math::

    P(E \\mid o) = \\frac{L(o \\mid E)\\,P(E)}
                        {L(o \\mid E)\\,P(E) + L(o \\mid \\neg E)\\,(1 - P(E))}
"""

from __future__ import annotations

import logging
from dataclasses import dataclass, field

logger = logging.getLogger("bayesian_fusion")

# Source-type → analytical domain (shared with clustering)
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
# Result dataclass
# ======================================================================


@dataclass
class FusionResult:
    """Posterior confidence and full audit trail."""

    posterior_confidence: float  # final fused score (0–1)
    prior: float
    evidence_count: int
    domain_count: int
    source_types: list[str] = field(default_factory=list)
    update_history: list[dict] = field(default_factory=list)
    explanation: str = ""


# ======================================================================
# Engine
# ======================================================================


class BayesianFusionEngine:
    """Combine evidence from multiple sources via sequential Bayesian updating."""

    # P(source reports event | event IS real)
    SOURCE_RELIABILITY: dict[str, float] = {
        "api_acled": 0.80,
        "api_gdelt": 0.55,
        "api_firms": 0.75,
        "api_adsb": 0.70,
        "api_ais": 0.65,
        "api_radiation": 0.60,
        "api_noaa": 0.85,
        "api_gps_jamming": 0.50,
        "wifi_csi": 0.60,
        "rf_flipper": 0.55,
        "iss_ephemeris": 0.95,
        "historical_conflict": 0.70,
    }

    # P(source reports event | event is NOT real)
    SOURCE_FALSE_POSITIVE: dict[str, float] = {
        "api_acled": 0.05,
        "api_gdelt": 0.20,
        "api_firms": 0.10,
        "api_adsb": 0.05,
        "api_ais": 0.10,
        "api_radiation": 0.15,
        "api_noaa": 0.03,
        "api_gps_jamming": 0.25,
        "wifi_csi": 0.15,
        "rf_flipper": 0.20,
        "iss_ephemeris": 0.01,
        "historical_conflict": 0.10,
    }

    def __init__(self, base_prior: float = 0.10) -> None:
        """
        Args:
            base_prior: P(event is real) before any evidence. Low because
                most observation clusters are noise.
        """
        self.base_prior = base_prior

    # ------------------------------------------------------------------
    # Fusion
    # ------------------------------------------------------------------

    def fuse(
        self, source_observations: list[tuple[str, float]]
    ) -> FusionResult:
        """Fuse evidence from ``(source_type, raw_confidence)`` pairs.

        Returns a :class:`FusionResult` with the posterior and an
        auditable update history.
        """
        if not source_observations:
            return FusionResult(
                posterior_confidence=self.base_prior,
                prior=self.base_prior,
                evidence_count=0,
                domain_count=0,
                explanation="No evidence provided",
            )

        posterior = self.base_prior
        history: list[dict] = []
        sources: set[str] = set()

        for source_type, raw_conf in source_observations:
            sources.add(source_type)

            base_rel = self.SOURCE_RELIABILITY.get(source_type, 0.50)
            base_fp = self.SOURCE_FALSE_POSITIVE.get(source_type, 0.15)

            # Modulate by the observation's own confidence
            likelihood = base_rel * raw_conf
            fp_likelihood = base_fp * (1.0 - raw_conf * 0.5)

            # Bayesian update
            num = likelihood * posterior
            den = num + fp_likelihood * (1.0 - posterior)
            new_post = num / den if den > 0 else posterior

            history.append(
                {
                    "source_type": source_type,
                    "raw_confidence": round(raw_conf, 4),
                    "likelihood": round(likelihood, 4),
                    "fp_likelihood": round(fp_likelihood, 4),
                    "prior": round(posterior, 4),
                    "posterior": round(new_post, 4),
                    "delta": round(new_post - posterior, 4),
                }
            )
            posterior = new_post

        # Domain diversity bonus (caps at +0.10)
        domains: set[str] = set()
        for st in sources:
            domains.add(_DOMAIN_MAP.get(st, "other"))
        bonus = min(len(domains) - 1, 2) * 0.05
        posterior = min(posterior + bonus, 0.99)

        explanation = _build_explanation(
            posterior, self.base_prior, source_observations, domains
        )

        return FusionResult(
            posterior_confidence=round(posterior, 4),
            prior=self.base_prior,
            evidence_count=len(source_observations),
            domain_count=len(domains),
            source_types=sorted(sources),
            update_history=history,
            explanation=explanation,
        )

    def fuse_cluster(self, cluster) -> FusionResult:
        """Convenience: fuse evidence from an :class:`ObservationCluster`."""
        pairs: list[tuple[str, float]] = []
        for obs in cluster.observations:
            st = (
                obs.source_type
                if isinstance(obs.source_type, str)
                else obs.source_type.value
            )
            pairs.append((st, obs.confidence_raw or 0.5))
        return self.fuse(pairs)

    # ------------------------------------------------------------------
    # Reliability tuning
    # ------------------------------------------------------------------

    def update_reliability(
        self,
        source_type: str,
        new_reliability: float,
        new_fp_rate: float,
    ) -> None:
        """Update priors based on evaluation results."""
        self.SOURCE_RELIABILITY[source_type] = max(
            0.01, min(0.99, new_reliability)
        )
        self.SOURCE_FALSE_POSITIVE[source_type] = max(
            0.01, min(0.99, new_fp_rate)
        )
        logger.info(
            "Updated %s: reliability=%.3f, FP=%.3f",
            source_type,
            new_reliability,
            new_fp_rate,
        )


# ======================================================================
# Explanation helper
# ======================================================================


def _build_explanation(
    posterior: float,
    prior: float,
    source_obs: list[tuple[str, float]],
    domains: set[str],
) -> str:
    src_str = ", ".join(f"{st}({c:.2f})" for st, c in source_obs[:5])
    if len(source_obs) > 5:
        src_str += f" +{len(source_obs) - 5} more"

    return (
        f"Bayesian fusion: prior {prior:.2f} → posterior {posterior:.2f} "
        f"from {len(source_obs)} observation(s) across {len(domains)} domain(s). "
        f"Sources: {src_str}"
    )

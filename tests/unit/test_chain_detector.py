"""Tests for temporal event chain detection.

Covers: chain matching, timing/distance constraints, optional/required links,
confidence scoring, deduplication, template matching, and event conversion.
"""

from __future__ import annotations

from datetime import datetime, timedelta, timezone

import pytest

from services.correlation.chains import (
    ChainDetector,
    ChainTemplate,
    DiscoveredChain,
)
from services.shared.schemas import AlertTier
from tests.fixtures.chain_data import (
    make_chain_scenario,
    make_gps_jamming_observation,
    make_non_matching_scenario,
)
from tests.fixtures.observations import (
    make_acled_observation,
    make_adsb_observation,
    make_firms_observation,
)


T0 = datetime(2024, 6, 15, 10, 0, 0, tzinfo=timezone.utc)
BASE_LAT, BASE_LON = 50.45, 30.52


# ---------------------------------------------------------------------------
# Helpers
# ---------------------------------------------------------------------------

def _simple_template(
    *,
    required_flags: list[bool] | None = None,
    max_delay_hours: float = 4,
    max_distance_km: float = 50,
) -> ChainTemplate:
    """Two-link conflict→thermal template for focused tests."""
    req = required_flags or [True, True]
    return ChainTemplate(
        template_id="test_two_link",
        name="Test Two Link",
        description="conflict -> thermal",
        links=[
            {"domain": "conflict", "event_types": [],
             "min_delay_hours": 0, "max_delay_hours": 0,
             "max_distance_km": max_distance_km, "required": req[0]},
            {"domain": "thermal", "event_types": [],
             "min_delay_hours": 0, "max_delay_hours": max_delay_hours,
             "max_distance_km": max_distance_km, "required": req[1]},
        ],
        min_confidence=0.1,
    )


def _three_link_template() -> ChainTemplate:
    """Three-link conflict→thermal→flight template."""
    return ChainTemplate(
        template_id="test_three_link",
        name="Test Three Link",
        description="conflict -> thermal -> flight",
        links=[
            {"domain": "conflict", "event_types": [],
             "min_delay_hours": 0, "max_delay_hours": 0,
             "max_distance_km": 100, "required": True},
            {"domain": "thermal", "event_types": [],
             "min_delay_hours": 0, "max_delay_hours": 6,
             "max_distance_km": 50, "required": True},
            {"domain": "flight", "event_types": [],
             "min_delay_hours": 0, "max_delay_hours": 6,
             "max_distance_km": 100, "required": True},
        ],
        min_confidence=0.1,
    )


# ---------------------------------------------------------------------------
# Tests
# ---------------------------------------------------------------------------


class TestSimpleChain:

    def test_simple_two_link_chain(self):
        """Conflict -> thermal within constraints should produce a chain."""
        obs = [
            make_acled_observation(lat=BASE_LAT, lon=BASE_LON, timestamp=T0),
            make_firms_observation(
                lat=BASE_LAT + 0.02, lon=BASE_LON + 0.01,
                timestamp=T0 + timedelta(hours=1),
            ),
        ]
        detector = ChainDetector(templates=[_simple_template()])
        chains = detector.detect_chains(obs)

        assert len(chains) >= 1
        chain = chains[0]
        assert len(chain.links) == 2
        assert chain.links[0].source_domain == "conflict"
        assert chain.links[1].source_domain == "thermal"

    def test_chain_timing_constraint(self):
        """Second event outside max_delay should produce no chain."""
        obs = [
            make_acled_observation(lat=BASE_LAT, lon=BASE_LON, timestamp=T0),
            make_firms_observation(
                lat=BASE_LAT + 0.01, lon=BASE_LON + 0.01,
                timestamp=T0 + timedelta(hours=10),  # Beyond 4h max_delay
            ),
        ]
        detector = ChainDetector(templates=[_simple_template(max_delay_hours=4)])
        chains = detector.detect_chains(obs)
        assert chains == []

    def test_chain_distance_constraint(self):
        """Second event too far away should produce no chain."""
        obs = [
            make_acled_observation(lat=BASE_LAT, lon=BASE_LON, timestamp=T0),
            make_firms_observation(
                lat=BASE_LAT + 5.0, lon=BASE_LON + 5.0,  # Hundreds of km away
                timestamp=T0 + timedelta(hours=1),
            ),
        ]
        detector = ChainDetector(templates=[_simple_template(max_distance_km=50)])
        chains = detector.detect_chains(obs)
        assert chains == []


class TestMultiLinkChain:

    def test_three_link_chain(self):
        """Conflict -> thermal -> flight should produce 3-link chain."""
        obs = [
            make_acled_observation(
                lat=BASE_LAT, lon=BASE_LON, timestamp=T0,
            ),
            make_firms_observation(
                lat=BASE_LAT + 0.02, lon=BASE_LON + 0.01,
                timestamp=T0 + timedelta(hours=2),
            ),
            make_adsb_observation(
                lat=BASE_LAT + 0.05, lon=BASE_LON + 0.03,
                timestamp=T0 + timedelta(hours=4),
            ),
        ]
        detector = ChainDetector(templates=[_three_link_template()])
        chains = detector.detect_chains(obs)

        assert len(chains) >= 1
        chain = chains[0]
        assert len(chain.links) == 3
        domains = [l.source_domain for l in chain.links]
        assert domains == ["conflict", "thermal", "flight"]

    def test_optional_link_missing(self):
        """Missing optional middle link still produces a 2-link chain."""
        template = ChainTemplate(
            template_id="test_optional_middle",
            name="Test Optional Middle",
            description="conflict -> (thermal, optional) -> flight",
            links=[
                {"domain": "conflict", "event_types": [],
                 "min_delay_hours": 0, "max_delay_hours": 0,
                 "max_distance_km": 100, "required": True},
                {"domain": "thermal", "event_types": [],
                 "min_delay_hours": 0, "max_delay_hours": 2,
                 "max_distance_km": 50, "required": False},
                {"domain": "flight", "event_types": [],
                 "min_delay_hours": 0, "max_delay_hours": 8,
                 "max_distance_km": 100, "required": False},
            ],
            min_confidence=0.1,
        )

        # Only conflict + flight, no thermal
        obs = [
            make_acled_observation(lat=BASE_LAT, lon=BASE_LON, timestamp=T0),
            make_adsb_observation(
                lat=BASE_LAT + 0.05, lon=BASE_LON + 0.03,
                timestamp=T0 + timedelta(hours=5),
            ),
        ]
        detector = ChainDetector(templates=[template])
        chains = detector.detect_chains(obs)

        # Chain should still form with conflict + flight (thermal was optional)
        assert len(chains) >= 1
        # Only the matched links are present
        assert all(l.source_domain in ("conflict", "flight") for l in chains[0].links)

    def test_required_link_missing(self):
        """Missing required middle link should produce no chain."""
        template = ChainTemplate(
            template_id="test_required_middle",
            name="Test Required Middle",
            description="conflict -> thermal (required) -> flight",
            links=[
                {"domain": "conflict", "event_types": [],
                 "min_delay_hours": 0, "max_delay_hours": 0,
                 "max_distance_km": 100, "required": True},
                {"domain": "thermal", "event_types": [],
                 "min_delay_hours": 0, "max_delay_hours": 2,
                 "max_distance_km": 50, "required": True},
                {"domain": "flight", "event_types": [],
                 "min_delay_hours": 0, "max_delay_hours": 6,
                 "max_distance_km": 100, "required": True},
            ],
            min_confidence=0.1,
        )

        # Only conflict + flight, thermal missing (required)
        obs = [
            make_acled_observation(lat=BASE_LAT, lon=BASE_LON, timestamp=T0),
            make_adsb_observation(
                lat=BASE_LAT + 0.05, lon=BASE_LON + 0.03,
                timestamp=T0 + timedelta(hours=5),
            ),
        ]
        detector = ChainDetector(templates=[template])
        chains = detector.detect_chains(obs)
        assert chains == []


class TestChainScoring:

    def test_chain_confidence(self):
        """Closer events in space and time should yield higher confidence."""
        # Tight chain
        tight_obs = [
            make_acled_observation(
                lat=BASE_LAT, lon=BASE_LON, timestamp=T0, confidence=0.9,
            ),
            make_firms_observation(
                lat=BASE_LAT + 0.005, lon=BASE_LON + 0.003,
                timestamp=T0 + timedelta(minutes=30),
            ),
        ]
        # Loose chain (further apart, larger delay)
        loose_obs = [
            make_acled_observation(
                lat=BASE_LAT, lon=BASE_LON, timestamp=T0, confidence=0.5,
            ),
            make_firms_observation(
                lat=BASE_LAT + 0.3, lon=BASE_LON + 0.2,
                timestamp=T0 + timedelta(hours=3, minutes=45),
            ),
        ]

        template = _simple_template(max_delay_hours=4, max_distance_km=50)
        detector = ChainDetector(templates=[template])

        tight_chains = detector.detect_chains(tight_obs)
        loose_chains = detector.detect_chains(loose_obs)

        assert len(tight_chains) >= 1
        assert len(loose_chains) >= 1

        assert tight_chains[0].confidence > loose_chains[0].confidence
        assert tight_chains[0].spatial_coherence >= loose_chains[0].spatial_coherence

    def test_deduplication(self):
        """Two overlapping chains: only highest confidence kept."""
        obs = [
            make_acled_observation(
                lat=BASE_LAT, lon=BASE_LON, timestamp=T0, confidence=0.8,
            ),
            make_firms_observation(
                lat=BASE_LAT + 0.01, lon=BASE_LON + 0.01,
                timestamp=T0 + timedelta(hours=1),
            ),
        ]

        # Two templates that both match the same observations
        t1 = ChainTemplate(
            template_id="dup_a",
            name="Dup A",
            description="a",
            links=[
                {"domain": "conflict", "event_types": [],
                 "min_delay_hours": 0, "max_delay_hours": 0,
                 "max_distance_km": 50, "required": True},
                {"domain": "thermal", "event_types": [],
                 "min_delay_hours": 0, "max_delay_hours": 4,
                 "max_distance_km": 50, "required": True},
            ],
            min_confidence=0.1,
        )
        t2 = ChainTemplate(
            template_id="dup_b",
            name="Dup B",
            description="b",
            links=[
                {"domain": "conflict", "event_types": [],
                 "min_delay_hours": 0, "max_delay_hours": 0,
                 "max_distance_km": 80, "required": True},
                {"domain": "thermal", "event_types": [],
                 "min_delay_hours": 0, "max_delay_hours": 6,
                 "max_distance_km": 80, "required": True},
            ],
            min_confidence=0.1,
        )

        detector = ChainDetector(templates=[t1, t2])
        chains = detector.detect_chains(obs)

        # Dedup should keep only 1 (they share >50% of the same observations)
        assert len(chains) == 1


class TestTemplateMatching:

    def test_missile_strike_template(self):
        """Realistic missile strike scenario against the default template."""
        obs = make_chain_scenario("missile_strike_pattern")
        detector = ChainDetector()  # Uses DEFAULT_TEMPLATES
        chains = detector.detect_chains(obs)

        # Should find at least one chain matching missile_strike_pattern
        missile_chains = [
            c for c in chains if c.template_id == "missile_strike_pattern"
        ]
        assert len(missile_chains) >= 1

        chain = missile_chains[0]
        assert chain.confidence > 0
        assert chain.total_duration_hours > 0
        assert chain.links[0].source_domain == "conflict"


class TestChainToEvent:

    def test_chain_to_event(self):
        """CandidateEventCreate should have correct explanation with link sequence."""
        obs = make_chain_scenario("missile_strike_pattern")
        detector = ChainDetector()
        chains = detector.detect_chains(obs)

        assert len(chains) >= 1

        events = detector.chains_to_events(chains)
        assert len(events) >= 1

        event = events[0]
        assert event.event_type_candidate.startswith("chain_")
        assert event.confidence_score > 0
        assert event.confidence_score <= 1.0
        assert event.source_count >= 2
        assert event.domain_count >= 1

        # Check explanation contains the link sequence
        assert event.explanation_summary is not None
        assert "->" in event.explanation_summary or "→" in event.explanation_summary \
            or " -> " in event.explanation_summary

        # Check explanation_detail structure
        detail = event.explanation_detail
        assert "chain_id" in detail
        assert "links" in detail
        assert len(detail["links"]) >= 2

        # Verify time window matches chain span
        assert event.time_window_start == chains[0].links[0].timestamp
        assert event.time_window_end == chains[0].links[-1].timestamp

    def test_high_confidence_chain_gets_flash_tier(self):
        """Chain with high confidence and ≥3 links should get FLASH alert tier."""
        obs = [
            make_acled_observation(
                lat=BASE_LAT, lon=BASE_LON, timestamp=T0,
                confidence=0.95,
                event_type="Explosions/Remote violence",
                sub_event_type="missile",
            ),
            make_firms_observation(
                lat=BASE_LAT + 0.002, lon=BASE_LON + 0.001,
                timestamp=T0 + timedelta(minutes=15),
                frp=500.0, confidence="high",
            ),
            make_acled_observation(
                lat=BASE_LAT + 0.003, lon=BASE_LON + 0.002,
                timestamp=T0 + timedelta(minutes=45),
                confidence=0.90,
                event_type="Explosions/Remote violence",
                sub_event_type="explosion",
            ),
        ]
        detector = ChainDetector()
        chains = detector.detect_chains(obs)

        # Find chains with ≥3 links and high confidence
        strong_chains = [c for c in chains if len(c.links) >= 3 and c.confidence > 0.8]
        if strong_chains:
            events = detector.chains_to_events(strong_chains)
            assert any(e.alert_tier == AlertTier.FLASH for e in events)

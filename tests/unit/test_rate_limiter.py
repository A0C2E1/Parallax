"""Tests for the adaptive rate limiter."""

from __future__ import annotations

import time

import pytest

from services.sources.rate_limiter import AdaptiveRateLimiter, RateLimitState


@pytest.fixture
def limiter():
    return AdaptiveRateLimiter()


class TestRateLimitState:
    def test_default_not_backed_off(self):
        state = RateLimitState(source_type="test", min_interval_seconds=1.0)
        assert not state.is_backed_off

    def test_seconds_until_allowed_after_request(self):
        state = RateLimitState(
            source_type="test",
            min_interval_seconds=5.0,
            last_request_at=time.monotonic(),
        )
        assert state.seconds_until_allowed > 0
        assert state.seconds_until_allowed <= 5.0

    def test_backoff_sets_future_time(self):
        state = RateLimitState(source_type="test", min_interval_seconds=1.0)
        state.backoff_until = time.monotonic() + 30
        assert state.is_backed_off
        assert state.seconds_until_allowed > 25


class TestWaitEnforcement:
    def test_first_request_no_wait(self, limiter):
        # First request should be allowed immediately
        assert limiter.is_allowed("api_acled")

    def test_rapid_requests_blocked(self, limiter):
        # Set last request to now
        state = limiter._ensure_state("api_firms")
        state.last_request_at = time.monotonic()
        # Should need to wait (FIRMS has 6s interval)
        assert not limiter.is_allowed("api_firms")
        assert state.seconds_until_allowed > 0


class TestBackoffBehavior:
    def test_429_triggers_backoff(self, limiter):
        limiter.record_response("api_acled", 429)
        state = limiter._states["api_acled"]
        assert state.is_backed_off
        assert state.consecutive_429s == 1
        assert state.total_429s == 1

    def test_exponential_backoff(self, limiter):
        # First 429: 30s
        limiter.record_response("api_acled", 429)
        s = limiter._states["api_acled"]
        first_wait = s.seconds_until_allowed

        # Reset backoff for next test
        s.backoff_until = 0

        # Second 429: 60s
        limiter.record_response("api_acled", 429)
        second_wait = s.seconds_until_allowed

        assert second_wait > first_wait
        assert s.consecutive_429s == 2

    def test_success_resets_consecutive(self, limiter):
        limiter.record_response("api_acled", 429)
        limiter.record_response("api_acled", 429)
        assert limiter._states["api_acled"].consecutive_429s == 2

        limiter.record_response("api_acled", 200)
        assert limiter._states["api_acled"].consecutive_429s == 0

    def test_503_short_backoff(self, limiter):
        limiter.record_response("api_gdelt", 503)
        state = limiter._states["api_gdelt"]
        assert state.is_backed_off
        assert state.total_503s == 1

    def test_max_backoff_capped(self, limiter):
        # 10 consecutive 429s
        for _ in range(10):
            limiter._states.setdefault(
                "api_firms", RateLimitState(source_type="api_firms", min_interval_seconds=6)
            )
            limiter.record_response("api_firms", 429)

        state = limiter._states["api_firms"]
        # Backoff should not exceed MAX_BACKOFF_SECONDS (600)
        assert state.seconds_until_allowed <= 601


class TestErrorHandling:
    def test_connection_error_backoff(self, limiter):
        limiter.record_error("api_adsb", "Connection refused")
        state = limiter._states["api_adsb"]
        assert state.is_backed_off


class TestStats:
    def test_stats_structure(self, limiter):
        limiter.record_response("api_acled", 200)
        limiter.record_response("api_acled", 200)
        limiter.record_response("api_acled", 429)

        stats = limiter.get_stats()
        assert "api_acled" in stats
        acled = stats["api_acled"]
        assert acled["total_requests"] == 0  # Requests are counted in wait_if_needed
        assert acled["total_429s"] == 1
        assert "is_backed_off" in acled
        assert "min_interval_seconds" in acled

    def test_unknown_source_auto_creates(self, limiter):
        limiter.record_response("new_source", 200)
        assert "new_source" in limiter._states


class TestDefaultLimits:
    def test_known_sources_configured(self, limiter):
        assert "api_acled" in limiter._states
        assert "api_firms" in limiter._states
        assert "api_adsb" in limiter._states

    def test_firms_interval(self, limiter):
        assert limiter._states["api_firms"].min_interval_seconds == 6.0

    def test_opensky_interval(self, limiter):
        assert limiter._states["api_adsb"].min_interval_seconds == 10.0

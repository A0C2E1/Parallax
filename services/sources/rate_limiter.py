"""Adaptive rate limit management for API sources.

Each API has different rate limits:
- OpenSky: 10s between requests (anonymous), 5s (authenticated)
- ACLED: 5 requests/second
- GDELT: No explicit limit, but aggressive crawling gets blocked
- FIRMS: 10 requests/minute per MAP_KEY
- Safecast: Fair use, no hard limit
- NOAA/USGS: 20 requests/second
- CelesTrak: Fair use, ~1 request/second recommended

This module:
1. Tracks request history per source
2. Enforces minimum intervals between requests
3. Detects rate limit responses (429, 503) and backs off exponentially
4. Provides stats for the operator dashboard
"""

from __future__ import annotations

import asyncio
import logging
import time
from dataclasses import dataclass, field


@dataclass
class RateLimitState:
    """Per-source rate limit tracking."""

    source_type: str
    min_interval_seconds: float
    max_requests_per_minute: int = 0  # 0 = use interval only
    last_request_at: float = 0  # monotonic time
    consecutive_429s: int = 0
    backoff_until: float = 0  # monotonic time
    total_requests: int = 0
    total_429s: int = 0
    total_503s: int = 0

    @property
    def is_backed_off(self) -> bool:
        return time.monotonic() < self.backoff_until

    @property
    def seconds_until_allowed(self) -> float:
        now = time.monotonic()
        if self.is_backed_off:
            return max(0, self.backoff_until - now)
        return max(0, self.min_interval_seconds - (now - self.last_request_at))

    @property
    def effective_interval(self) -> float:
        """Current interval including any backoff."""
        if self.is_backed_off:
            return self.backoff_until - time.monotonic()
        return self.min_interval_seconds


class AdaptiveRateLimiter:
    """Manages rate limits across all API sources."""

    # Default rate limits per source type
    DEFAULT_LIMITS: dict[str, dict] = {
        "api_acled": {"min_interval": 0.25, "max_per_minute": 5},
        "api_gdelt": {"min_interval": 2.0, "max_per_minute": 20},
        "api_firms": {"min_interval": 6.0, "max_per_minute": 10},
        "api_adsb": {"min_interval": 10.0, "max_per_minute": 6},
        "api_ais": {"min_interval": 5.0, "max_per_minute": 10},
        "api_radiation": {"min_interval": 2.0, "max_per_minute": 20},
        "api_noaa": {"min_interval": 0.1, "max_per_minute": 60},
        "iss_ephemeris": {"min_interval": 5.0, "max_per_minute": 10},
        "api_gps_jamming": {"min_interval": 0, "max_per_minute": 0},  # Derived, no API
    }

    # Maximum backoff (10 minutes)
    MAX_BACKOFF_SECONDS = 600

    def __init__(self):
        self.logger = logging.getLogger("rate_limiter")
        self._states: dict[str, RateLimitState] = {}
        self._init_defaults()

    def _init_defaults(self):
        """Initialize states for all known sources."""
        for source_type, limits in self.DEFAULT_LIMITS.items():
            self._states[source_type] = RateLimitState(
                source_type=source_type,
                min_interval_seconds=limits["min_interval"],
                max_requests_per_minute=limits.get("max_per_minute", 0),
            )

    def _ensure_state(self, source_type: str) -> RateLimitState:
        """Get or create state for a source."""
        if source_type not in self._states:
            self._states[source_type] = RateLimitState(
                source_type=source_type,
                min_interval_seconds=1.0,  # Conservative default
            )
        return self._states[source_type]

    async def wait_if_needed(self, source_type: str):
        """Wait until the rate limit allows a request.

        Call before each outbound API request. Non-blocking if no wait needed.
        """
        state = self._ensure_state(source_type)
        wait_time = state.seconds_until_allowed

        if wait_time > 0:
            self.logger.debug(
                "%s: rate limit wait %.1fs%s",
                source_type, wait_time,
                " (backoff)" if state.is_backed_off else "",
            )
            await asyncio.sleep(wait_time)

        state.last_request_at = time.monotonic()
        state.total_requests += 1

    def record_response(self, source_type: str, status_code: int):
        """Record an API response status. Triggers backoff on 429/503.

        Call after each API response, even successful ones (resets backoff).
        """
        state = self._ensure_state(source_type)

        if status_code == 429:
            state.total_429s += 1
            state.consecutive_429s += 1
            backoff = min(
                30 * (2 ** (state.consecutive_429s - 1)),
                self.MAX_BACKOFF_SECONDS,
            )
            state.backoff_until = time.monotonic() + backoff
            self.logger.warning(
                "%s: 429 rate limited (#%d). Backing off %ds",
                source_type, state.consecutive_429s, backoff,
            )
        elif status_code == 503:
            state.total_503s += 1
            # Shorter backoff for 503 (service unavailable, often transient)
            state.backoff_until = time.monotonic() + 30
            self.logger.warning("%s: 503 service unavailable. 30s backoff", source_type)
        elif 200 <= status_code < 300:
            # Success — reset consecutive 429 counter
            state.consecutive_429s = 0

    def record_error(self, source_type: str, error: str = ""):
        """Record a connection error (timeout, DNS, etc.). Mild backoff."""
        state = self._ensure_state(source_type)
        # 10s backoff for connection errors
        state.backoff_until = time.monotonic() + 10
        self.logger.debug("%s: connection error, 10s backoff: %s", source_type, error[:100])

    def is_allowed(self, source_type: str) -> bool:
        """Check if a request is currently allowed without waiting."""
        state = self._ensure_state(source_type)
        return state.seconds_until_allowed <= 0

    def get_stats(self) -> dict[str, dict]:
        """Get rate limit state for all sources."""
        return {
            st: {
                "total_requests": s.total_requests,
                "total_429s": s.total_429s,
                "total_503s": s.total_503s,
                "is_backed_off": s.is_backed_off,
                "seconds_until_allowed": round(s.seconds_until_allowed, 1),
                "consecutive_429s": s.consecutive_429s,
                "min_interval_seconds": s.min_interval_seconds,
                "effective_interval_seconds": round(s.effective_interval, 1),
            }
            for st, s in sorted(self._states.items())
        }


# ---------------------------------------------------------------------------
# Singleton
# ---------------------------------------------------------------------------

_limiter: AdaptiveRateLimiter | None = None


def get_rate_limiter() -> AdaptiveRateLimiter:
    """Get or create the singleton AdaptiveRateLimiter."""
    global _limiter
    if _limiter is None:
        _limiter = AdaptiveRateLimiter()
    return _limiter

"""Abstract base class for all API source modules (Crucix pattern).

Every source module inherits from BaseSource and implements fetch() and
health_check(). Sources are standalone, testable units that return normalized
ObservationCreate objects. A source must never crash the sweep — all errors
are caught and logged internally.

Rate limiting is integrated: call rate_limited_get() instead of raw HTTP
for automatic rate limit compliance and backoff handling.
"""

from __future__ import annotations

import abc
import logging

import httpx

from services.shared.schemas import ObservationCreate, SourceType


class BaseSource(abc.ABC):
    """Abstract base for all API source modules."""

    source_type: SourceType
    source_name: str
    sweep_interval_seconds: int = 900  # 15 min default

    def __init__(self, config: dict | None = None):
        self.config = config or {}
        self.logger = logging.getLogger(f"source.{self.source_name}")
        self._client: httpx.AsyncClient | None = None

    async def get_client(self) -> httpx.AsyncClient:
        """Return a reusable async HTTP client, creating one if needed."""
        if self._client is None or self._client.is_closed:
            self._client = httpx.AsyncClient(timeout=30.0)
        return self._client

    async def rate_limited_get(self, url: str, **kwargs) -> httpx.Response:
        """HTTP GET with automatic rate limit compliance.

        Waits if rate limit requires it, records the response status for
        backoff management. Use this instead of direct client.get() for
        all external API calls.
        """
        from services.sources.rate_limiter import get_rate_limiter

        limiter = get_rate_limiter()
        source_val = self.source_type.value if hasattr(self.source_type, 'value') else str(self.source_type)

        await limiter.wait_if_needed(source_val)

        client = await self.get_client()
        try:
            response = await client.get(url, **kwargs)
            limiter.record_response(source_val, response.status_code)
            return response
        except (httpx.ConnectError, httpx.TimeoutException) as exc:
            limiter.record_error(source_val, str(exc))
            raise

    async def rate_limited_post(self, url: str, **kwargs) -> httpx.Response:
        """HTTP POST with automatic rate limit compliance."""
        from services.sources.rate_limiter import get_rate_limiter

        limiter = get_rate_limiter()
        source_val = self.source_type.value if hasattr(self.source_type, 'value') else str(self.source_type)

        await limiter.wait_if_needed(source_val)

        client = await self.get_client()
        try:
            response = await client.post(url, **kwargs)
            limiter.record_response(source_val, response.status_code)
            return response
        except (httpx.ConnectError, httpx.TimeoutException) as exc:
            limiter.record_error(source_val, str(exc))
            raise

    @abc.abstractmethod
    async def fetch(self) -> list[ObservationCreate]:
        """Fetch data from the source and return normalized Observations.

        Must handle its own errors gracefully — never crash the sweep.
        """
        ...

    @abc.abstractmethod
    async def health_check(self) -> bool:
        """Return True if the source API is reachable and responding."""
        ...

    async def close(self) -> None:
        """Shut down the HTTP client cleanly."""
        if self._client and not self._client.is_closed:
            await self._client.aclose()

    def _make_observation(self, **kwargs) -> ObservationCreate:
        """Helper to create an ObservationCreate with source_type pre-filled."""
        return ObservationCreate(
            source_type=self.source_type,
            source_name=self.source_name,
            **kwargs,
        )

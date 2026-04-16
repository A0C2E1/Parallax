"""Tests for security headers and CORS configuration."""

from __future__ import annotations

from unittest.mock import AsyncMock, MagicMock

import pytest

from services.api.main import SecurityHeadersMiddleware


class TestSecurityHeaders:

    @pytest.mark.asyncio
    async def test_nosniff_header(self):
        """X-Content-Type-Options: nosniff is set."""
        response = await _dispatch_through_middleware()
        assert response.headers["X-Content-Type-Options"] == "nosniff"

    @pytest.mark.asyncio
    async def test_frame_options(self):
        """X-Frame-Options: DENY prevents clickjacking."""
        response = await _dispatch_through_middleware()
        assert response.headers["X-Frame-Options"] == "DENY"

    @pytest.mark.asyncio
    async def test_xss_protection(self):
        """X-XSS-Protection header is set."""
        response = await _dispatch_through_middleware()
        assert "1" in response.headers["X-XSS-Protection"]
        assert "mode=block" in response.headers["X-XSS-Protection"]

    @pytest.mark.asyncio
    async def test_csp_header(self):
        """Content-Security-Policy is present and restrictive."""
        response = await _dispatch_through_middleware()
        csp = response.headers["Content-Security-Policy"]
        assert "default-src 'none'" in csp
        assert "frame-ancestors 'none'" in csp

    @pytest.mark.asyncio
    async def test_referrer_policy(self):
        """Referrer-Policy limits referrer leakage."""
        response = await _dispatch_through_middleware()
        assert response.headers["Referrer-Policy"] == "strict-origin-when-cross-origin"

    @pytest.mark.asyncio
    async def test_cache_control_on_authenticated(self):
        """Authenticated requests get Cache-Control: no-store."""
        response = await _dispatch_through_middleware(api_key="test-key-123")
        assert "no-store" in response.headers.get("Cache-Control", "")

    @pytest.mark.asyncio
    async def test_no_cache_control_on_anonymous(self):
        """Anonymous requests don't get forced Cache-Control."""
        response = await _dispatch_through_middleware(api_key=None)
        assert "no-store" not in response.headers.get("Cache-Control", "")


class TestCORSConfiguration:

    def test_allowed_origins_not_wildcard(self):
        """ALLOWED_ORIGINS does not contain '*'."""
        from services.api.main import ALLOWED_ORIGINS

        assert "*" not in ALLOWED_ORIGINS

    def test_localhost_in_allowed(self):
        """localhost:3000 is in the default allowed origins."""
        from services.api.main import ALLOWED_ORIGINS

        assert any("localhost" in o for o in ALLOWED_ORIGINS)

    def test_cluster_node_in_allowed(self):
        """nexus-admin IP is in allowed origins."""
        from services.api.main import ALLOWED_ORIGINS

        assert any("10.0.20.5" in o for o in ALLOWED_ORIGINS)


# ---------------------------------------------------------------------------
# Helper: dispatch a mock request through SecurityHeadersMiddleware
# ---------------------------------------------------------------------------


async def _dispatch_through_middleware(
    api_key: str | None = None,
) -> MagicMock:
    """Create a fake request/response and push through the middleware."""

    # Build mock request
    request = MagicMock()
    request.method = "GET"
    request.url.path = "/api/v1/test"
    headers = {}
    if api_key:
        headers["X-API-Key"] = api_key
    request.headers = headers
    request.query_params = {}

    # Build mock response with a real dict for headers
    response = MagicMock()
    response.headers = {}

    # Middleware calls call_next(request) → returns response
    async def call_next(req):
        return response

    middleware = SecurityHeadersMiddleware(app=MagicMock())
    result = await middleware.dispatch(request, call_next)

    return result

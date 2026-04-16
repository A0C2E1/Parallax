"""Tests for audit logging (unit-level, mocked DB)."""

from __future__ import annotations

from unittest.mock import AsyncMock, MagicMock, patch

import pytest

from services.api.audit import AuditLogger, AuditMiddleware


class TestAuditLogger:

    @pytest.mark.asyncio
    async def test_mutation_logged(self):
        """POST request creates an audit log entry."""
        logger = AuditLogger()
        logger.enabled = True

        # Mock the DB write
        mock_session = MagicMock()
        mock_session.execute = AsyncMock()
        mock_session.commit = AsyncMock()

        with patch("services.db.engine.async_session_factory") as mock_factory:
            mock_ctx = AsyncMock()
            mock_ctx.__aenter__ = AsyncMock(return_value=mock_session)
            mock_ctx.__aexit__ = AsyncMock(return_value=False)
            mock_factory.return_value = mock_ctx

            await logger.log(
                action="POST /api/v1/observations",
                user="operator1",
                role="operator",
                resource_type="observations",
                success=True,
            )

            mock_session.execute.assert_called_once()
            mock_session.commit.assert_called_once()

    @pytest.mark.asyncio
    async def test_auth_failure_logged(self):
        """Auth failure logs with success=False."""
        logger = AuditLogger()
        logger.enabled = True

        with patch("services.db.engine.async_session_factory") as mock_factory:
            mock_session = MagicMock()
            mock_session.execute = AsyncMock()
            mock_session.commit = AsyncMock()
            mock_ctx = AsyncMock()
            mock_ctx.__aenter__ = AsyncMock(return_value=mock_session)
            mock_ctx.__aexit__ = AsyncMock(return_value=False)
            mock_factory.return_value = mock_ctx

            await logger.log_auth(
                "login_failed",
                user="unknown",
                success=False,
                detail={"reason": "invalid key"},
            )

            call_args = mock_session.execute.call_args
            params = call_args[0][1] if len(call_args[0]) > 1 else call_args[1]
            assert params["success"] is False

    @pytest.mark.asyncio
    async def test_workflow_action_logged(self):
        """Event review creates audit entry with verdict."""
        logger = AuditLogger()
        logger.enabled = True

        with patch("services.db.engine.async_session_factory") as mock_factory:
            mock_session = MagicMock()
            mock_session.execute = AsyncMock()
            mock_session.commit = AsyncMock()
            mock_ctx = AsyncMock()
            mock_ctx.__aenter__ = AsyncMock(return_value=mock_session)
            mock_ctx.__aexit__ = AsyncMock(return_value=False)
            mock_factory.return_value = mock_ctx

            await logger.log_workflow(
                "confirmed",
                user="operator1",
                event_id="evt-123",
                detail={"verdict": "confirmed", "notes": "verified"},
            )

            call_args = mock_session.execute.call_args
            params = call_args[0][1] if len(call_args[0]) > 1 else call_args[1]
            assert params["action"] == "workflow.confirmed"
            assert params["rid"] == "evt-123"

    @pytest.mark.asyncio
    async def test_disabled_skips_logging(self):
        """Disabled logger does nothing."""
        logger = AuditLogger()
        logger.enabled = False

        # Should not raise, should not call DB
        await logger.log(action="test", user="x")

    @pytest.mark.asyncio
    async def test_db_failure_does_not_crash(self):
        """DB write failure is caught and doesn't propagate."""
        logger = AuditLogger()
        logger.enabled = True

        with patch("services.db.engine.async_session_factory") as mock_factory:
            mock_factory.side_effect = RuntimeError("DB down")

            # Should not raise
            await logger.log(action="test", user="x")


class TestAuditMiddleware:

    def test_resource_type_extraction(self):
        assert AuditMiddleware._extract_resource_type("/api/v1/events/123") == "events"
        assert AuditMiddleware._extract_resource_type("/api/v1/observations") == "observations"
        assert AuditMiddleware._extract_resource_type("/api/v1/keys") == "keys"

    def test_resource_id_extraction(self):
        assert AuditMiddleware._extract_resource_id("/api/v1/events/abc-123") == "abc-123"
        assert AuditMiddleware._extract_resource_id("/api/v1/keys") == ""

    def test_skip_paths(self):
        """Health and docs paths are in the skip set."""
        skip = AuditMiddleware._SKIP_PREFIXES
        assert any("/health".startswith(p) for p in skip)
        assert any("/docs".startswith(p) for p in skip)

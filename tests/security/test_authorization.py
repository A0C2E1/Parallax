"""Tests for role-based authorization."""

from __future__ import annotations

import pytest
from fastapi import HTTPException

from services.api.auth import Role, require_role, get_current_user
from tests.fixtures.auth_fixtures import (
    create_test_auth_manager,
    make_mock_request,
)


class TestRoleHierarchy:

    def test_admin_has_all_permissions(self):
        assert Role.ADMIN.has_permission(Role.ADMIN)
        assert Role.ADMIN.has_permission(Role.OPERATOR)
        assert Role.ADMIN.has_permission(Role.VIEWER)

    def test_operator_has_operator_and_viewer(self):
        assert Role.OPERATOR.has_permission(Role.OPERATOR)
        assert Role.OPERATOR.has_permission(Role.VIEWER)
        assert not Role.OPERATOR.has_permission(Role.ADMIN)

    def test_viewer_only_has_viewer(self):
        assert Role.VIEWER.has_permission(Role.VIEWER)
        assert not Role.VIEWER.has_permission(Role.OPERATOR)
        assert not Role.VIEWER.has_permission(Role.ADMIN)


class TestViewerAccess:

    @pytest.mark.asyncio
    async def test_viewer_can_read(self):
        """Viewer role passes the get_current_user check."""
        manager, store = create_test_auth_manager()
        raw_key = store.add_key(role="viewer", user_name="viewer1")
        request = make_mock_request(api_key=raw_key)

        user = await manager.authenticate(request)
        assert user["role"] == Role.VIEWER
        assert user["authenticated"] is True

    @pytest.mark.asyncio
    async def test_viewer_cannot_mutate(self):
        """Viewer role fails the require_role(OPERATOR) check."""
        user_ctx = {
            "user": "viewer1",
            "role": Role.VIEWER,
            "authenticated": True,
            "key_id": "k1",
        }

        checker = require_role(Role.OPERATOR)
        with pytest.raises(HTTPException) as exc_info:
            await checker(user=user_ctx)

        assert exc_info.value.status_code == 403
        assert "operator" in exc_info.value.detail.lower()


class TestOperatorAccess:

    @pytest.mark.asyncio
    async def test_operator_can_mutate(self):
        """Operator role passes require_role(OPERATOR)."""
        user_ctx = {
            "user": "op1",
            "role": Role.OPERATOR,
            "authenticated": True,
            "key_id": "k2",
        }

        checker = require_role(Role.OPERATOR)
        result = await checker(user=user_ctx)
        assert result["user"] == "op1"

    @pytest.mark.asyncio
    async def test_operator_cannot_admin(self):
        """Operator role fails require_role(ADMIN)."""
        user_ctx = {
            "user": "op1",
            "role": Role.OPERATOR,
            "authenticated": True,
            "key_id": "k2",
        }

        checker = require_role(Role.ADMIN)
        with pytest.raises(HTTPException) as exc_info:
            await checker(user=user_ctx)

        assert exc_info.value.status_code == 403
        assert "admin" in exc_info.value.detail.lower()


class TestAdminAccess:

    @pytest.mark.asyncio
    async def test_admin_can_everything(self):
        """Admin role passes all role checks."""
        user_ctx = {
            "user": "admin1",
            "role": Role.ADMIN,
            "authenticated": True,
            "key_id": "k3",
        }

        for required in (Role.VIEWER, Role.OPERATOR, Role.ADMIN):
            checker = require_role(required)
            result = await checker(user=user_ctx)
            assert result["user"] == "admin1"

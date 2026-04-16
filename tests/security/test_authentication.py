"""Tests for API key authentication logic."""

from __future__ import annotations

from datetime import datetime, timedelta, timezone

import pytest
from fastapi import HTTPException

from services.api.auth import Role, generate_api_key, hash_key
from tests.fixtures.auth_fixtures import (
    MockKeyStore,
    create_test_auth_manager,
    make_mock_request,
)


class TestAnonymousAccess:

    @pytest.mark.asyncio
    async def test_no_key_gets_viewer(self):
        """Without API key and AUTH_REQUIRED=false, get viewer access."""
        manager, _ = create_test_auth_manager(auth_required=False)
        request = make_mock_request(api_key=None)

        result = await manager.authenticate(request)

        assert result["user"] == "anonymous"
        assert result["role"] == Role.VIEWER
        assert result["authenticated"] is False

    @pytest.mark.asyncio
    async def test_no_key_rejected_when_required(self):
        """With AUTH_REQUIRED=true and no key, get 401."""
        manager, _ = create_test_auth_manager(auth_required=True)
        request = make_mock_request(api_key=None)

        with pytest.raises(HTTPException) as exc_info:
            await manager.authenticate(request)

        assert exc_info.value.status_code == 401


class TestKeyAuthentication:

    @pytest.mark.asyncio
    async def test_valid_key_authenticates(self):
        """Valid API key returns correct user context."""
        manager, store = create_test_auth_manager()
        raw_key = store.add_key(role="operator", user_name="op1")
        request = make_mock_request(api_key=raw_key)

        result = await manager.authenticate(request)

        assert result["user"] == "op1"
        assert result["role"] == Role.OPERATOR
        assert result["authenticated"] is True
        assert result["key_id"] is not None

    @pytest.mark.asyncio
    async def test_invalid_key_rejected(self):
        """Garbage API key raises 401."""
        manager, _ = create_test_auth_manager(auth_required=True)
        request = make_mock_request(api_key="totally-bogus-key-12345")

        with pytest.raises(HTTPException) as exc_info:
            await manager.authenticate(request)

        assert exc_info.value.status_code == 401
        assert "Invalid" in exc_info.value.detail

    @pytest.mark.asyncio
    async def test_revoked_key_rejected(self):
        """Revoked key raises 401."""
        manager, store = create_test_auth_manager(auth_required=True)
        raw_key = store.add_key(role="operator", revoked=True)
        request = make_mock_request(api_key=raw_key)

        with pytest.raises(HTTPException) as exc_info:
            await manager.authenticate(request)

        assert exc_info.value.status_code == 401
        assert "revoked" in exc_info.value.detail.lower()

    @pytest.mark.asyncio
    async def test_expired_key_rejected(self):
        """Expired key raises 401."""
        manager, store = create_test_auth_manager(auth_required=True)
        past = datetime.now(timezone.utc) - timedelta(days=1)
        raw_key = store.add_key(role="viewer", expires_at=past)
        request = make_mock_request(api_key=raw_key)

        with pytest.raises(HTTPException) as exc_info:
            await manager.authenticate(request)

        assert exc_info.value.status_code == 401
        assert "expired" in exc_info.value.detail.lower()

    @pytest.mark.asyncio
    async def test_future_expiry_accepted(self):
        """Key with future expiry authenticates successfully."""
        manager, store = create_test_auth_manager()
        future = datetime.now(timezone.utc) + timedelta(days=30)
        raw_key = store.add_key(role="viewer", expires_at=future)
        request = make_mock_request(api_key=raw_key)

        result = await manager.authenticate(request)
        assert result["authenticated"] is True


class TestKeyHashing:

    def test_key_hash_not_reversible(self):
        """SHA-256 hash of a key cannot derive the original key."""
        raw_key = generate_api_key()
        hashed = hash_key(raw_key)

        assert len(hashed) == 64  # SHA-256 hex
        assert raw_key not in hashed
        assert hashed != raw_key

    def test_same_key_same_hash(self):
        """Hashing is deterministic."""
        key = generate_api_key()
        assert hash_key(key) == hash_key(key)

    def test_different_keys_different_hashes(self):
        """Different keys produce different hashes."""
        k1 = generate_api_key()
        k2 = generate_api_key()
        assert hash_key(k1) != hash_key(k2)


class TestCaching:

    @pytest.mark.asyncio
    async def test_cached_key_returns_same_context(self):
        """Second auth with same key uses cache, not DB."""
        manager, store = create_test_auth_manager()
        raw_key = store.add_key(role="admin", user_name="cached_user")
        request = make_mock_request(api_key=raw_key)

        r1 = await manager.authenticate(request)
        r2 = await manager.authenticate(request)

        assert r1["user"] == r2["user"] == "cached_user"

    @pytest.mark.asyncio
    async def test_cache_invalidation(self):
        """After invalidation, key is re-looked-up from store."""
        manager, store = create_test_auth_manager()
        raw_key = store.add_key(role="viewer", user_name="u1")
        request = make_mock_request(api_key=raw_key)

        await manager.authenticate(request)
        manager.invalidate_cache()

        # Revoke in store
        key_hash_val = hash_key(raw_key)
        store.keys[key_hash_val]["revoked"] = True

        with pytest.raises(HTTPException) as exc_info:
            await manager.authenticate(request)

        assert exc_info.value.status_code == 401

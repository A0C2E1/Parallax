"""Shared auth fixtures for security tests.

Provides helpers to create, look up, and clean up API keys without
requiring a real database. Uses the AuthManager's in-memory cache
and a mock ``_lookup_key`` to simulate DB-backed key storage.
"""

from __future__ import annotations

import hashlib
import secrets
from datetime import datetime, timedelta, timezone
from unittest.mock import AsyncMock, patch
from uuid import uuid4

from services.api.auth import AuthManager, Role, generate_api_key, hash_key


class MockKeyStore:
    """In-memory API key store that replaces the DB lookup."""

    def __init__(self):
        self.keys: dict[str, dict] = {}  # key_hash -> key_data

    def add_key(
        self,
        role: str = "viewer",
        user_name: str = "test_user",
        *,
        revoked: bool = False,
        expires_at: datetime | None = None,
    ) -> str:
        """Create a key and return the raw key string."""
        raw_key = generate_api_key()
        key_hash_val = hash_key(raw_key)
        key_id = str(uuid4())

        self.keys[key_hash_val] = {
            "key_id": key_id,
            "key_prefix": raw_key[:8],
            "user_name": user_name,
            "role": role,
            "revoked": revoked,
            "expires_at": expires_at.isoformat() if expires_at else None,
        }
        return raw_key

    async def lookup(self, key_hash: str) -> dict | None:
        return self.keys.get(key_hash)


def create_test_auth_manager(
    store: MockKeyStore | None = None,
    auth_required: bool = False,
) -> tuple[AuthManager, MockKeyStore]:
    """Create an AuthManager wired to a MockKeyStore.

    Returns ``(manager, store)`` so tests can add keys to the store and
    then authenticate against the manager.
    """
    if store is None:
        store = MockKeyStore()

    manager = AuthManager()
    manager.auth_required = auth_required
    manager._lookup_key = store.lookup  # type: ignore[assignment]
    manager._touch_key = AsyncMock()  # type: ignore[assignment]
    manager.invalidate_cache()
    return manager, store


def make_mock_request(
    api_key: str | None = None,
    method: str = "GET",
    path: str = "/api/v1/test",
    client_host: str = "127.0.0.1",
) -> object:
    """Create a mock FastAPI Request with optional X-API-Key header."""
    from unittest.mock import MagicMock

    request = MagicMock()
    request.method = method
    request.url.path = path

    headers = {}
    if api_key is not None:
        headers["X-API-Key"] = api_key
    request.headers = headers
    request.query_params = {}
    request.client = MagicMock()
    request.client.host = client_host
    return request

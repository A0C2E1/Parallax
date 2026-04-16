"""Tests for the IPFS client (httpx-level mocking, no real IPFS)."""

from __future__ import annotations

import json
from unittest.mock import AsyncMock, MagicMock, patch

import pytest

from services.archival.ipfs_client import IPFSClient


# ---------------------------------------------------------------------------
# Helpers
# ---------------------------------------------------------------------------

def _mock_response(status: int = 200, body: dict | bytes | None = None):
    """Build a fake httpx.Response."""
    resp = MagicMock()
    resp.status_code = status
    resp.raise_for_status = MagicMock()
    if status >= 400:
        from httpx import HTTPStatusError
        resp.raise_for_status.side_effect = HTTPStatusError(
            f"HTTP {status}", request=MagicMock(), response=resp,
        )
    if isinstance(body, dict):
        resp.json.return_value = body
        resp.content = json.dumps(body).encode()
    elif isinstance(body, bytes):
        resp.content = body
        try:
            resp.json.return_value = json.loads(body)
        except (json.JSONDecodeError, UnicodeDecodeError):
            resp.json.side_effect = json.JSONDecodeError("not json", "", 0)
    else:
        resp.json.return_value = {}
        resp.content = b""
    return resp


def _client_with_mock(mock_client: AsyncMock) -> IPFSClient:
    """Create an IPFSClient that uses a pre-built mock httpx client."""
    c = IPFSClient(api_url="http://test:5001", timeout_seconds=1)
    c._client = mock_client
    return c


# ---------------------------------------------------------------------------
# Tests
# ---------------------------------------------------------------------------


class TestAddAndGet:

    @pytest.mark.asyncio
    async def test_add_and_get_bytes(self):
        data = b"hello ipfs"
        cid = "QmTest123"

        mock_http = AsyncMock()
        mock_http.is_closed = False
        mock_http.post = AsyncMock(side_effect=[
            _mock_response(200, {"Hash": cid, "Size": str(len(data))}),
            _mock_response(200, body=data),
        ])

        client = _client_with_mock(mock_http)

        result_cid = await client.add_bytes(data)
        assert result_cid == cid

        result_data = await client.get_bytes(cid)
        assert result_data == data

    @pytest.mark.asyncio
    async def test_add_json(self):
        obj = {"key": "value", "count": 42}
        cid = "QmJsonTest"

        mock_http = AsyncMock()
        mock_http.is_closed = False
        mock_http.post = AsyncMock(return_value=_mock_response(200, {"Hash": cid}))

        client = _client_with_mock(mock_http)
        result_cid = await client.add_json(obj)

        assert result_cid == cid
        assert client._stats["adds"] == 1

        # Verify the posted payload is compact JSON
        call_kwargs = mock_http.post.call_args
        files = call_kwargs.kwargs.get("files") or call_kwargs[1].get("files")
        assert files is not None


class TestErrorHandling:

    @pytest.mark.asyncio
    async def test_client_unavailable(self):
        mock_http = AsyncMock()
        mock_http.is_closed = False
        mock_http.post = AsyncMock(side_effect=ConnectionError("refused"))

        client = _client_with_mock(mock_http)

        result = await client.add_bytes(b"test")
        assert result is None
        assert client._stats["failures"] == 1

    @pytest.mark.asyncio
    async def test_timeout_handling(self):
        import httpx as httpx_mod

        mock_http = AsyncMock()
        mock_http.is_closed = False
        mock_http.post = AsyncMock(
            side_effect=httpx_mod.TimeoutException("timed out"),
        )

        client = _client_with_mock(mock_http)

        result = await client.get_bytes("QmTimeout")
        assert result is None
        assert client._stats["failures"] == 1

    @pytest.mark.asyncio
    async def test_is_available_when_down(self):
        mock_http = AsyncMock()
        mock_http.is_closed = False
        mock_http.post = AsyncMock(side_effect=ConnectionError("refused"))

        client = _client_with_mock(mock_http)
        assert await client.is_available() is False
        assert client._available is False


class TestPinning:

    @pytest.mark.asyncio
    async def test_pin_and_unpin(self):
        mock_http = AsyncMock()
        mock_http.is_closed = False
        mock_http.post = AsyncMock(return_value=_mock_response(200, {"Pins": ["QmAbc"]}))

        client = _client_with_mock(mock_http)

        assert await client.pin("QmAbc") is True
        assert client._stats["pins"] == 1

        assert await client.unpin("QmAbc") is True

    @pytest.mark.asyncio
    async def test_list_pins(self):
        pins_data = {"Keys": {"QmA": {"Type": "recursive"}, "QmB": {"Type": "recursive"}}}

        mock_http = AsyncMock()
        mock_http.is_closed = False
        mock_http.post = AsyncMock(return_value=_mock_response(200, pins_data))

        client = _client_with_mock(mock_http)
        pins = await client.list_pins()

        assert set(pins) == {"QmA", "QmB"}


class TestNodeInfo:

    @pytest.mark.asyncio
    async def test_node_info(self):
        id_resp = _mock_response(200, {
            "ID": "12D3KooWAbcdefghijklmn",
            "AgentVersion": "kubo/0.27.0",
            "Protocols": ["/ipfs/id/1.0.0", "/libp2p/circuit/relay"],
        })
        stat_resp = _mock_response(200, {
            "RepoSize": 500_000_000,
            "NumObjects": 1234,
            "StorageMax": 50_000_000_000,
        })

        mock_http = AsyncMock()
        mock_http.is_closed = False
        mock_http.post = AsyncMock(side_effect=[id_resp, stat_resp])

        client = _client_with_mock(mock_http)
        info = await client.get_node_info()

        assert "12D3KooWAbcdefg" in info["peer_id"]
        assert info["agent"] == "kubo/0.27.0"
        assert info["protocols"] == 2
        assert info["repo_size_mb"] == 500.0
        assert info["num_objects"] == 1234
        assert info["storage_max_mb"] == 50000.0


class TestStatsTracking:

    @pytest.mark.asyncio
    async def test_stats_tracking(self):
        mock_http = AsyncMock()
        mock_http.is_closed = False
        mock_http.post = AsyncMock(
            return_value=_mock_response(200, {"Hash": "QmStats"}),
        )

        client = _client_with_mock(mock_http)

        await client.add_bytes(b"one")
        await client.add_bytes(b"two")
        await client.add_bytes(b"three")

        stats = client.get_stats()
        assert stats["adds"] == 3
        assert stats["bytes_stored"] == len(b"one") + len(b"two") + len(b"three")
        assert stats["failures"] == 0

    @pytest.mark.asyncio
    async def test_size_limit(self):
        client = IPFSClient(max_file_size_mb=0.001)  # ~1 KB
        result = await client.add_bytes(b"x" * 2000)
        assert result is None

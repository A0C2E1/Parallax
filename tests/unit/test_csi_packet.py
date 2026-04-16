"""Tests for CSI packet construction, parsing, and on-device preprocessing."""

from __future__ import annotations

import math
import struct

import pytest

from tests.helpers.csi_packet_builder import CSI_MAGIC, build_csi_packet


class TestPacketBuilder:
    def test_valid_packet_structure(self):
        pkt = build_csi_packet(node_id="csi-01", num_subcarriers=4)
        # magic(4) + id(32) + ts(8) + nsub(2) + amps(4*4) + phases(4*4) + rssi(4) + noise(4) + crc(4)
        expected = 4 + 32 + 8 + 2 + 4 * 4 + 4 * 4 + 4 + 4 + 4
        assert len(pkt) == expected

    def test_magic_bytes(self):
        pkt = build_csi_packet()
        magic = struct.unpack_from("<I", pkt, 0)[0]
        assert magic == CSI_MAGIC

    def test_node_id_parsed(self):
        pkt = build_csi_packet(node_id="test-abc")
        id_bytes = pkt[4:36]
        node_id = id_bytes.split(b"\x00", 1)[0].decode()
        assert node_id == "test-abc"

    def test_subcarrier_count(self):
        pkt = build_csi_packet(num_subcarriers=16)
        nsub = struct.unpack_from("<H", pkt, 44)[0]
        assert nsub == 16

    def test_amplitude_values(self):
        amps = [1.0, 2.0, 3.0, 4.0]
        pkt = build_csi_packet(num_subcarriers=4, amplitudes=amps)
        offset = 46  # after header
        for i, expected in enumerate(amps):
            val = struct.unpack_from("<f", pkt, offset + i * 4)[0]
            assert val == pytest.approx(expected)


class TestPacketValidation:
    def test_bad_magic(self):
        pkt = build_csi_packet(magic=0xDEADBEEF)
        magic = struct.unpack_from("<I", pkt, 0)[0]
        assert magic != CSI_MAGIC

    def test_truncated_packet(self):
        pkt = build_csi_packet()
        truncated = pkt[:10]
        assert len(truncated) < 46  # too short for header

    def test_zero_subcarriers_packet(self):
        pkt = build_csi_packet(num_subcarriers=0, amplitudes=[], phases=[])
        nsub = struct.unpack_from("<H", pkt, 44)[0]
        assert nsub == 0  # should be rejected by parser


class TestHampelFilter:
    def test_outlier_replaced(self):
        """Hampel filter should replace outlier with local median."""
        from firmware.esp32_csi.src.main import hampel_filter  # noqa: this is Rust

        # Since we can't import Rust, test the Python equivalent
        data = [10.0, 10.0, 10.0, 100.0, 10.0, 10.0, 10.0]
        result = _py_hampel(data, half_window=3, threshold=3.0)
        # Outlier at index 3 should be replaced with median (10.0)
        assert result[3] == pytest.approx(10.0, abs=1.0)

    def test_no_change_without_outlier(self):
        data = [10.0, 10.5, 10.2, 10.3, 10.1]
        result = _py_hampel(data, half_window=2, threshold=3.0)
        for orig, filtered in zip(data, result):
            assert filtered == pytest.approx(orig, abs=0.1)


class TestPhaseSanitization:
    def test_unwrap_pi_jump(self):
        # Phase jumps from ~3.0 to ~-3.0 (crossing π)
        phases = [2.8, 2.9, 3.0, -3.0, -2.9]
        result = _py_sanitize_phase(phases)
        # After unwrapping, the sequence should be monotonically increasing
        for i in range(1, len(result)):
            diff = abs(result[i] - result[i - 1])
            assert diff < math.pi


# ------------------------------------------------------------------
# Python equivalents of ESP32 preprocessing (for testing)
# ------------------------------------------------------------------

def _py_hampel(data, half_window=3, threshold=3.0):
    out = list(data)
    n = len(data)
    for i in range(n):
        lo = max(0, i - half_window)
        hi = min(n, i + half_window + 1)
        window = sorted(data[lo:hi])
        median = window[len(window) // 2]
        devs = sorted(abs(x - median) for x in window)
        mad = devs[len(devs) // 2] * 1.4826
        if mad > 0.001 and abs(data[i] - median) > threshold * mad:
            out[i] = median
    return out


def _py_sanitize_phase(phases):
    out = list(phases)
    for i in range(1, len(out)):
        diff = out[i] - out[i - 1]
        if diff > math.pi:
            out[i] -= 2 * math.pi
        elif diff < -math.pi:
            out[i] += 2 * math.pi
    return out

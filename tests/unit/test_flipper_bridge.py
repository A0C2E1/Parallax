"""Tests for the Flipper Zero serial bridge."""

from __future__ import annotations

import pytest

from firmware.flipper_bridge.flipper_bridge import FlipperBridge, _nmea_to_decimal


class TestKISSEncoding:
    def test_simple_payload(self):
        data = b"hello"
        frame = FlipperBridge.kiss_encode(data)
        assert frame[0] == 0xC0  # FEND
        assert frame[1] == 0x00  # data command
        assert frame[-1] == 0xC0  # FEND
        assert b"hello" in frame

    def test_fend_escaped(self):
        data = bytes([0xC0])  # FEND byte in payload
        frame = FlipperBridge.kiss_encode(data)
        # Should become FESC + TFEND (0xDB 0xDC)
        assert bytes([0xDB, 0xDC]) in frame
        assert frame.count(0xC0) == 2  # only start and end FENDs

    def test_fesc_escaped(self):
        data = bytes([0xDB])  # FESC byte in payload
        frame = FlipperBridge.kiss_encode(data)
        assert bytes([0xDB, 0xDD]) in frame

    def test_roundtrip(self):
        original = b'{"freq_hz":433920000,"rssi_dbm":-45}'
        frame = FlipperBridge.kiss_encode(original)
        # Decode: strip FENDs and command byte, unescape
        inner = frame[2:-1]  # skip FEND+cmd and trailing FEND
        decoded = bytearray()
        i = 0
        while i < len(inner):
            if inner[i] == 0xDB:
                i += 1
                if inner[i] == 0xDC:
                    decoded.append(0xC0)
                elif inner[i] == 0xDD:
                    decoded.append(0xDB)
            else:
                decoded.append(inner[i])
            i += 1
        assert bytes(decoded) == original


class TestSubGhzParsing:
    def test_parse_line(self):
        bridge = FlipperBridge(port="/dev/null")
        obs = bridge._parse_subghz("SubGhz Freq: 433920000 RSSI: -45.2 Mod: ASK Raw: AABB")
        assert obs is not None
        assert obs["freq_hz"] == 433920000
        assert obs["rssi_dbm"] == -45
        assert obs["modulation"] == "ASK"
        assert obs["raw_hex"] == "AABB"

    def test_parse_no_freq(self):
        bridge = FlipperBridge(port="/dev/null")
        assert bridge._parse_subghz("SubGhz some other output") is None


class TestGPSParsing:
    def test_nmea_north_east(self):
        lat = _nmea_to_decimal("5045.1234", "N")
        lon = _nmea_to_decimal("03052.5678", "E")
        assert lat == pytest.approx(50.752057, abs=0.001)
        assert lon == pytest.approx(30.876130, abs=0.001)

    def test_nmea_south_west(self):
        lat = _nmea_to_decimal("3351.1234", "S")
        lon = _nmea_to_decimal("07015.5678", "W")
        assert lat < 0
        assert lon < 0

    def test_nmea_empty(self):
        assert _nmea_to_decimal("", "N") == 0.0

    def test_gps_state_update(self):
        bridge = FlipperBridge(port="/dev/null")
        bridge._parse_gps("$GPGGA,120000,5045.1234,N,03052.5678,E,1,08,0.9,50,M,,,,*47")
        assert bridge._gps_lat is not None
        assert bridge._gps_lat > 50.0
        assert bridge._gps_lon > 30.0

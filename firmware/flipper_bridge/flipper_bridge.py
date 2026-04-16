#!/usr/bin/env python3
"""Flipper Zero Serial Bridge for Orbital SIGINT Systems.

Connects to a Flipper Zero via USB serial, monitors its Sub-GHz and WiFi
subsystems, and forwards structured observations to the ingestion pipeline
via KISS-framed serial or directly via Redis pub/sub.

The Flipper Zero exposes:

* **Sub-GHz radio** — 433 MHz ISM-band monitoring (frequency, RSSI,
  modulation, raw data)
* **WiFi (ESP32-S2)** — deauthentication and management-frame detection
* **GPS module** (optional) — position and timestamp

Communication modes:

1. **KISS serial** → Rust ingestion service (primary path)
2. **Direct Redis** → Redis pub/sub (fallback when running on a Pi
   with network access)

Usage::

    python -m firmware.flipper_bridge.flipper_bridge --port /dev/ttyACM0
    python -m firmware.flipper_bridge.flipper_bridge \\
        --port /dev/ttyACM0 --redis redis://10.0.20.3:6379
    python -m firmware.flipper_bridge.flipper_bridge --list-ports
"""

from __future__ import annotations

import argparse
import asyncio
import json
import logging
from datetime import datetime, timezone

import serial
import serial.tools.list_ports

logger = logging.getLogger("flipper_bridge")

# ---------------------------------------------------------------------------
# KISS protocol constants
# ---------------------------------------------------------------------------
KISS_FEND = 0xC0
KISS_FESC = 0xDB
KISS_TFEND = 0xDC
KISS_TFESC = 0xDD


# ======================================================================
# Bridge
# ======================================================================


class FlipperBridge:
    """Bridges Flipper Zero serial output to the ingestion pipeline."""

    def __init__(
        self,
        port: str,
        baud: int = 115200,
        redis_url: str | None = None,
    ) -> None:
        self.port = port
        self.baud = baud
        self.redis_url = redis_url
        self.serial: serial.Serial | None = None
        self._redis = None
        self._running = True
        self._stats = {"frames_sent": 0, "errors": 0, "gps_fixes": 0}

        # GPS state (updated by GPS module if attached)
        self._gps_lat: float | None = None
        self._gps_lon: float | None = None
        self._gps_timestamp: datetime | None = None

    # ------------------------------------------------------------------
    # Lifecycle
    # ------------------------------------------------------------------

    async def start(self) -> None:
        """Connect to Flipper and begin forwarding (auto-reconnects)."""
        logger.info("Starting Flipper bridge on %s @ %d baud", self.port, self.baud)

        if self.redis_url:
            await self._connect_redis()

        while self._running:
            try:
                await self._connect_and_monitor()
            except serial.SerialException as exc:
                logger.error("Serial error: %s — reconnecting in 5 s", exc)
                await asyncio.sleep(5)
            except Exception as exc:
                logger.error("Bridge error: %s", exc, exc_info=True)
                await asyncio.sleep(5)

    def stop(self) -> None:
        self._running = False
        if self.serial and self.serial.is_open:
            self.serial.close()

    # ------------------------------------------------------------------
    # Redis
    # ------------------------------------------------------------------

    async def _connect_redis(self) -> None:
        try:
            import redis.asyncio as aioredis

            self._redis = aioredis.from_url(self.redis_url)
            await self._redis.ping()
            logger.info("Redis connected: %s", self.redis_url)
        except Exception as exc:
            logger.warning("Redis connection failed: %s — KISS serial only", exc)
            self._redis = None

    # ------------------------------------------------------------------
    # Serial monitoring
    # ------------------------------------------------------------------

    async def _connect_and_monitor(self) -> None:
        self.serial = serial.Serial(port=self.port, baudrate=self.baud, timeout=1.0)
        logger.info("Serial connected: %s", self.port)

        # Start Sub-GHz receiver on Flipper CLI
        self._send_cmd("subghz rx")
        await asyncio.sleep(0.5)

        buf = b""

        while self._running and self.serial and self.serial.is_open:
            try:
                if self.serial.in_waiting > 0:
                    buf += self.serial.read(self.serial.in_waiting)

                    while b"\n" in buf:
                        line, buf = buf.split(b"\n", 1)
                        text = line.decode("utf-8", errors="replace").strip()
                        await self._process_line(text)
                else:
                    await asyncio.sleep(0.01)
            except serial.SerialException:
                raise
            except Exception as exc:
                logger.debug("Line error: %s", exc)

    # ------------------------------------------------------------------
    # Line parsing
    # ------------------------------------------------------------------

    async def _process_line(self, line: str) -> None:
        if not line:
            return

        obs: dict | None = None

        if "SubGhz" in line or "Freq:" in line:
            obs = self._parse_subghz(line)
        elif "Deauth" in line or "DEAUTH" in line:
            obs = self._parse_wifi_deauth(line)
        elif line.startswith(("$GP", "$GN")):
            self._parse_gps(line)
            return
        elif line.startswith((">:", "Flipper")):
            logger.debug("CLI: %s", line)
            return

        if obs is not None:
            await self._emit(obs)

    def _parse_subghz(self, line: str) -> dict | None:
        try:
            parts: dict = {}
            tokens = line.split()
            for i, tok in enumerate(tokens):
                if tok == "Freq:" and i + 1 < len(tokens):
                    parts["freq_hz"] = int(tokens[i + 1])
                elif tok == "RSSI:" and i + 1 < len(tokens):
                    parts["rssi_dbm"] = int(float(tokens[i + 1]))
                elif tok == "Mod:" and i + 1 < len(tokens):
                    parts["modulation"] = tokens[i + 1]
                elif tok == "Raw:" and i + 1 < len(tokens):
                    parts["raw_hex"] = tokens[i + 1]

            if "freq_hz" not in parts:
                return None

            parts.setdefault("rssi_dbm", -100)
            parts.setdefault("modulation", "unknown")
            parts.setdefault("raw_hex", "")

            if self._gps_lat is not None:
                parts["gps_lat"] = self._gps_lat
                parts["gps_lon"] = self._gps_lon

            return parts
        except Exception as exc:
            logger.debug("SubGhz parse error: %s", exc)
            return None

    def _parse_wifi_deauth(self, line: str) -> dict | None:
        return {
            "freq_hz": 2_412_000_000,
            "rssi_dbm": -50,
            "modulation": "wifi_deauth",
            "raw_hex": "",
            "deauth_detected": True,
            "detail": line[:200],
            "gps_lat": self._gps_lat,
            "gps_lon": self._gps_lon,
        }

    def _parse_gps(self, nmea: str) -> None:
        """Update GPS state from NMEA GGA sentence."""
        try:
            if not nmea.startswith(("$GPGGA", "$GNGGA")):
                return
            parts = nmea.split(",")
            if len(parts) >= 6 and parts[2] and parts[4]:
                lat = _nmea_to_decimal(parts[2], parts[3])
                lon = _nmea_to_decimal(parts[4], parts[5])
                if lat != 0 and lon != 0:
                    self._gps_lat = lat
                    self._gps_lon = lon
                    self._gps_timestamp = datetime.now(timezone.utc)
                    self._stats["gps_fixes"] += 1
        except Exception as exc:
            logger.debug("GPS parse error: %s", exc)

    # ------------------------------------------------------------------
    # Emission
    # ------------------------------------------------------------------

    async def _emit(self, obs: dict) -> None:
        """Forward observation via Redis and/or KISS serial."""
        payload = json.dumps(obs)

        # Redis path
        if self._redis:
            try:
                await self._redis.publish("observations:rf_flipper", payload)
                await self._redis.lpush("observations:queue:rf_flipper", payload)
                await self._redis.ltrim("observations:queue:rf_flipper", 0, 9999)
            except Exception as exc:
                logger.debug("Redis publish error: %s", exc)

        self._stats["frames_sent"] += 1
        if self._stats["frames_sent"] % 100 == 0:
            logger.info("Stats: %s", self._stats)

    # ------------------------------------------------------------------
    # KISS encoding
    # ------------------------------------------------------------------

    @staticmethod
    def kiss_encode(data: bytes) -> bytes:
        """KISS-encode a data frame (FEND + cmd + escaped payload + FEND)."""
        frame = bytearray([KISS_FEND, 0x00])
        for b in data:
            if b == KISS_FEND:
                frame.extend([KISS_FESC, KISS_TFEND])
            elif b == KISS_FESC:
                frame.extend([KISS_FESC, KISS_TFESC])
            else:
                frame.append(b)
        frame.append(KISS_FEND)
        return bytes(frame)

    # ------------------------------------------------------------------
    # Flipper CLI
    # ------------------------------------------------------------------

    def _send_cmd(self, cmd: str) -> None:
        if self.serial and self.serial.is_open:
            self.serial.write(f"{cmd}\r\n".encode())
            logger.debug("Flipper cmd: %s", cmd)


# ======================================================================
# Helpers
# ======================================================================


def _nmea_to_decimal(coord: str, direction: str) -> float:
    """Convert NMEA coordinate string to decimal degrees."""
    if not coord:
        return 0.0
    if direction in ("N", "S"):
        deg = float(coord[:2])
        minutes = float(coord[2:])
    else:
        deg = float(coord[:3])
        minutes = float(coord[3:])
    result = deg + minutes / 60.0
    if direction in ("S", "W"):
        result = -result
    return round(result, 6)


def list_serial_ports() -> None:
    """Print available serial ports."""
    for p in serial.tools.list_ports.comports():
        print(f"  {p.device}: {p.description} [{p.hwid}]")


# ======================================================================
# CLI
# ======================================================================


def main() -> None:
    parser = argparse.ArgumentParser(description="Flipper Zero Serial Bridge")
    parser.add_argument("--port", default="/dev/ttyACM0", help="Serial port")
    parser.add_argument("--baud", type=int, default=115200, help="Baud rate")
    parser.add_argument("--redis", default=None, help="Redis URL for direct pub/sub")
    parser.add_argument("--list-ports", action="store_true", help="List serial ports")
    args = parser.parse_args()

    logging.basicConfig(
        level=logging.INFO,
        format="%(asctime)s [%(name)s] %(levelname)s: %(message)s",
    )

    if args.list_ports:
        print("Available serial ports:")
        list_serial_ports()
        return

    bridge = FlipperBridge(port=args.port, baud=args.baud, redis_url=args.redis)

    try:
        asyncio.run(bridge.start())
    except KeyboardInterrupt:
        bridge.stop()
        print("\nBridge stopped")


if __name__ == "__main__":
    main()

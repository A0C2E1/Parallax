"""Build binary CSI packets matching the ESP32-S3 / Rust ingestion protocol.

Used by tests to construct valid and malformed packets.
"""

from __future__ import annotations

import struct

CSI_MAGIC = 0x4353_4930  # "CSI0"


def build_csi_packet(
    node_id: str = "test-node",
    num_subcarriers: int = 8,
    amplitudes: list[float] | None = None,
    phases: list[float] | None = None,
    rssi: int = -45,
    noise_floor: int = -90,
    timestamp_us: int = 1_718_451_600_000_000,  # 2024-06-15T14:00:00Z
    magic: int = CSI_MAGIC,
    include_crc: bool = True,
) -> bytes:
    """Construct a binary CSI packet.

    Returns ``bytes`` matching the protocol::

        magic(4) + node_id(32) + timestamp_us(8) + nsub(2)
        + amplitudes(N*4) + phases(N*4)
        + rssi(4) + noise(4) + crc(4)
    """
    if amplitudes is None:
        amplitudes = [20.0 + i * 0.5 for i in range(num_subcarriers)]
    if phases is None:
        phases = [i * 0.1 for i in range(num_subcarriers)]

    assert len(amplitudes) == num_subcarriers
    assert len(phases) == num_subcarriers

    buf = bytearray()

    # Magic (4 bytes LE)
    buf.extend(struct.pack("<I", magic))

    # Node ID (32 bytes, null-padded)
    id_bytes = node_id.encode("utf-8")[:31]
    buf.extend(id_bytes)
    buf.extend(b"\x00" * (32 - len(id_bytes)))

    # Timestamp (8 bytes LE)
    buf.extend(struct.pack("<Q", timestamp_us))

    # Num subcarriers (2 bytes LE)
    buf.extend(struct.pack("<H", num_subcarriers))

    # Amplitude array (f32 LE each)
    for a in amplitudes:
        buf.extend(struct.pack("<f", a))

    # Phase array (f32 LE each)
    for p in phases:
        buf.extend(struct.pack("<f", p))

    # RSSI (i32 LE)
    buf.extend(struct.pack("<i", rssi))

    # Noise floor (i32 LE)
    buf.extend(struct.pack("<i", noise_floor))

    # CRC32 placeholder
    if include_crc:
        buf.extend(struct.pack("<I", 0))

    return bytes(buf)

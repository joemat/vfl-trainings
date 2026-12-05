"""Kompakte Speicherung der bereinigten Zeit/Distanz-Reihe (Format-Version 1).

Binär: little-endian float64-Paare (Sekunden seit erstem Punkt, kumulierte Distanz in m),
zlib-komprimiert.
"""

import struct
import zlib

FORMAT_VERSION = 1
MAX_POINTS = 200_000


def encode(times: list[float], distances: list[float]) -> bytes:
    if len(times) != len(distances) or len(times) > MAX_POINTS:
        raise ValueError("Ungültige Trackgröße")
    t0 = times[0] if times else 0.0
    flat: list[float] = []
    for t, d in zip(times, distances, strict=True):
        flat.extend((t - t0, d))
    return zlib.compress(struct.pack(f"<{len(flat)}d", *flat), 6)


def decode(data: bytes) -> tuple[list[float], list[float]]:
    d = zlib.decompressobj()
    raw = d.decompress(data, MAX_POINTS * 16 + 1)
    if len(raw) > MAX_POINTS * 16 or len(raw) % 16:
        raise ValueError("Ungültige Trackdaten")
    flat = struct.unpack(f"<{len(raw) // 8}d", raw)
    return list(flat[0::2]), list(flat[1::2])

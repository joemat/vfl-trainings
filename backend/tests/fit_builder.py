"""Minimal FIT encoder for tests (record + session, without SDK)."""

import struct
from datetime import UTC, datetime

_FIT_EPOCH = datetime(1989, 12, 31, tzinfo=UTC)
_UINT32, _SINT32, _ENUM = 0x86, 0x85, 0x00


def _crc(data: bytes) -> int:
    table = [0x0000, 0xCC01, 0xD801, 0x1400, 0xF001, 0x3C00, 0x2800, 0xE401,
             0xA001, 0x6C00, 0x7800, 0xB401, 0x5000, 0x9C01, 0x8801, 0x4400]  # fmt: skip
    crc = 0
    for byte in data:
        for nibble in (byte & 0xF, byte >> 4):
            tmp = table[crc & 0xF]
            crc = (crc >> 4) & 0x0FFF
            crc = crc ^ tmp ^ table[nibble]
    return crc


def _definition(local: int, global_num: int, fields: list[tuple[int, int, int]]) -> bytes:
    out = struct.pack("<BBBHB", 0x40 | local, 0, 0, global_num, len(fields))
    for num, size, base in fields:
        out += struct.pack("<BBB", num, size, base)
    return out


def _fit_ts(dt: datetime) -> int:
    return int((dt - _FIT_EPOCH).total_seconds())


def build_fit(
    start: datetime,
    records: list[tuple[float, float | None, tuple[float, float] | None]],
    sport: int = 1,  # 1 = running, 2 = cycling
    total_distance_m: float | None = None,
    elapsed_s: float | None = None,
) -> bytes:
    """records: (Sekunden seit Start, kumulierte Distanz in m | None, (lat, lon) | None)."""
    body = b""
    rec_fields = [(253, 4, _UINT32), (5, 4, _UINT32), (0, 4, _SINT32), (1, 4, _SINT32)]
    body += _definition(0, 20, rec_fields)
    invalid32, invalid_s = 0xFFFFFFFF, 0x7FFFFFFF
    for offset, dist, pos in records:
        ts = _fit_ts(start) + int(offset)
        lat = lon = invalid_s
        if pos:
            lat, lon = (int(v * 2**31 / 180) for v in pos)
        d = invalid32 if dist is None else int(round(dist * 100))
        body += struct.pack("<BIIii", 0, ts, d, lat, lon)
    last = records[-1]
    sess_fields = [(2, 4, _UINT32), (7, 4, _UINT32), (9, 4, _UINT32), (5, 1, _ENUM)]
    body += _definition(1, 18, sess_fields)
    dist = total_distance_m if total_distance_m is not None else (last[1] or 0.0)
    el = elapsed_s if elapsed_s is not None else last[0]
    body += struct.pack("<BIIIB", 1, _fit_ts(start), int(el * 1000), int(dist * 100), sport)
    header = struct.pack("<BBHI4s", 14, 0x20, 2132, len(body), b".FIT")
    header += struct.pack("<H", _crc(header))
    payload = header + body
    return payload + struct.pack("<H", _crc(payload))


def steady_fit(start: datetime, speed: float = 4.0, total_m: float = 6000, **kw: object) -> bytes:
    n = int(total_m / speed)
    return build_fit(start, [(i, i * speed, None) for i in range(n + 1)], **kw)  # type: ignore[arg-type]

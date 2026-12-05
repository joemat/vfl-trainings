"""Berechnung der schnellsten zusammenhängenden Abschnitte (Bestzeiten) aus Trackdaten.

Reine Funktionen ohne Datenbank-, Garmin- oder FIT-Bezug. Details: docs/best-efforts.md.

Einheiten: Zeit in Sekunden (float), Distanz in Metern (float).
"""

from __future__ import annotations

import math
from bisect import bisect_left, bisect_right
from collections.abc import Iterable, Sequence
from dataclasses import dataclass, field

ALGORITHM_VERSION = 1
TARGET_DISTANCES_M: tuple[int, ...] = (1000, 5000, 10000, 20000)

# Segmente (zwischen zwei aufeinanderfolgenden Punkten) schneller als 12,5 m/s (~1:20 min/km)
# gelten als GPS-/Datensprung. Weltrekord-Sprintspitzen liegen darunter nur für <10 s; über
# eine Aufzeichnungsintervall-Länge im Dauerlauf ist das unerreichbar.
MAX_SEGMENT_SPEED_MPS = 12.5
# Mindestanteil der Punkte, der Distanzwerte (bzw. Koordinaten) haben muss.
MIN_COVERAGE = 0.8
_EPS = 1e-6
_EARTH_RADIUS_M = 6_371_008.8


@dataclass(frozen=True, slots=True)
class TrackPoint:
    time_s: float | None
    distance_m: float | None = None
    lat: float | None = None
    lon: float | None = None


@dataclass(frozen=True, slots=True)
class Effort:
    target_m: int
    duration_s: float
    start_offset_m: float  # Distanz ab Aktivitätsbeginn, bei der der Abschnitt startet


@dataclass(slots=True)
class ResolvedTrack:
    """Bereinigte Reihe: streng steigende Zeit, nicht fallende kumulierte Distanz."""

    times: list[float] = field(default_factory=list)
    distances: list[float] = field(default_factory=list)
    method: str = "none"  # "recorded" | "haversine" | "none"
    dropped: int = 0

    @property
    def total_distance_m(self) -> float:
        return self.distances[-1] - self.distances[0] if len(self.distances) > 1 else 0.0


def _finite(v: float | None) -> bool:
    return v is not None and math.isfinite(v)


def _valid_position(p: TrackPoint) -> bool:
    return _finite(p.lat) and _finite(p.lon) and abs(p.lat) <= 90 and abs(p.lon) <= 180  # type: ignore[arg-type]


def haversine_m(lat1: float, lon1: float, lat2: float, lon2: float) -> float:
    p1, p2 = math.radians(lat1), math.radians(lat2)
    a = (
        math.sin((p2 - p1) / 2) ** 2
        + math.cos(p1) * math.cos(p2) * math.sin(math.radians(lon2 - lon1) / 2) ** 2
    )
    return 2 * _EARTH_RADIUS_M * math.asin(min(1.0, math.sqrt(a)))


def resolve_track(points: Iterable[TrackPoint]) -> ResolvedTrack:
    """Bereinigt Rohpunkte und bestimmt die kumulierte Distanz.

    1. Punkte ohne endliche Zeit, mit nicht steigender Zeit (Duplikate, Rückwärtssprünge)
       werden verworfen.
    2. Hat >= 80 % der Punkte eine kumulierte Distanz, wird sie verwendet ("recorded");
       Punkte mit fehlender oder fallender Distanz werden verworfen.
    3. Sonst, falls >= 80 % gültige Koordinaten haben, wird die Strecke als Summe der
       Haversine-Distanzen aufeinanderfolgender Punkte berechnet ("haversine").
    4. Andernfalls ist die Aktivität nicht auswertbar.
    """
    raw = list(points)
    ordered: list[TrackPoint] = []
    last_t = -math.inf
    for p in raw:
        if not _finite(p.time_s) or p.time_s <= last_t:  # type: ignore[operator]
            continue
        ordered.append(p)
        last_t = p.time_s  # type: ignore[assignment]

    result = ResolvedTrack()
    if len(ordered) < 2:
        result.dropped = len(raw)
        return result

    n = len(ordered)
    with_distance = sum(
        1
        for p in ordered
        if p.distance_m is not None and _finite(p.distance_m) and p.distance_m >= 0
    )
    with_position = sum(1 for p in ordered if _valid_position(p))

    if with_distance >= MIN_COVERAGE * n:
        result.method = "recorded"
        last_d = -math.inf
        for p in ordered:
            d = p.distance_m
            if not _finite(d) or d < 0 or d < last_d:  # type: ignore[operator]
                continue
            result.times.append(p.time_s)  # type: ignore[arg-type]
            result.distances.append(d)  # type: ignore[arg-type]
            last_d = d  # type: ignore[assignment]
    elif with_position >= MIN_COVERAGE * n:
        result.method = "haversine"
        prev: TrackPoint | None = None
        cumulative = 0.0
        for p in ordered:
            if not _valid_position(p):
                continue
            if prev is not None:
                cumulative += haversine_m(prev.lat, prev.lon, p.lat, p.lon)  # type: ignore[arg-type]
            result.times.append(p.time_s)  # type: ignore[arg-type]
            result.distances.append(cumulative)
            prev = p
    else:
        result.dropped = len(raw)
        return result

    result.dropped = len(raw) - len(result.times)
    if len(result.times) < 2:
        result.method = "none"
        result.times, result.distances = [], []
    return result


def split_sections(
    times: Sequence[float],
    distances: Sequence[float],
    max_speed_mps: float = MAX_SEGMENT_SPEED_MPS,
) -> list[tuple[list[float], list[float]]]:
    """Trennt die Reihe an unplausiblen Segmenten (Geschwindigkeit > max_speed_mps).

    Kein Abschnitt darf eine solche Stelle überspannen; die Strecke des Sprungs zählt nicht mit.
    """
    sections: list[tuple[list[float], list[float]]] = []
    if not times:
        return sections
    cur_t, cur_d = [times[0]], [distances[0]]
    for i in range(1, len(times)):
        dt = times[i] - times[i - 1]
        dd = distances[i] - distances[i - 1]
        if dt <= 0 or dd / dt > max_speed_mps:
            sections.append((cur_t, cur_d))
            cur_t, cur_d = [times[i]], [distances[i]]
        else:
            cur_t.append(times[i])
            cur_d.append(distances[i])
    sections.append((cur_t, cur_d))
    return [s for s in sections if len(s[0]) >= 2]


def _time_at_window_start(t: Sequence[float], d: Sequence[float], s: float) -> float:
    """Zeit bei Distanz s; bei Distanz-Plateau (Stillstand) die späteste Zeit."""
    idx = min(max(bisect_right(d, s + _EPS) - 1, 0), len(d) - 2)
    if abs(d[idx] - s) <= _EPS or s <= d[idx]:
        return t[idx]
    span = d[idx + 1] - d[idx]
    if span <= 0:
        return t[idx + 1]
    frac = min(max((s - d[idx]) / span, 0.0), 1.0)
    return t[idx] + frac * (t[idx + 1] - t[idx])


def _time_at_window_end(t: Sequence[float], d: Sequence[float], e: float) -> float:
    """Zeit bei Distanz e; bei Distanz-Plateau (Stillstand) die früheste Zeit."""
    idx = bisect_left(d, e - _EPS)
    if idx >= len(d):
        return t[-1]
    if idx == 0 or abs(d[idx] - e) <= _EPS:
        return t[idx]
    span = d[idx] - d[idx - 1]
    if span <= 0:
        return t[idx]
    frac = min(max((e - d[idx - 1]) / span, 0.0), 1.0)
    return t[idx - 1] + frac * (t[idx] - t[idx - 1])


def _best_in_section(
    t: Sequence[float], d: Sequence[float], target: float
) -> tuple[float, float] | None:
    """Kürzeste Dauer und Startdistanz eines Fensters exakt `target` Meter in einer Sektion.

    Die Zeit ist stückweise linear in der Fensterposition; das Minimum liegt daher dort, wo
    Fensterstart oder -ende auf einem Trackpunkt liegt. Beide Fälle werden geprüft.
    """
    if d[-1] - d[0] < target - _EPS:
        return None
    best: tuple[float, float] | None = None
    for j in range(len(d)):
        if d[j] - d[0] >= target - _EPS:  # Ende auf Punkt j, Start interpoliert
            start = max(d[j] - target, d[0])
            dur = t[j] - _time_at_window_start(t, d, start)
            if best is None or dur < best[0]:
                best = (dur, start)
        if d[-1] - d[j] >= target - _EPS:  # Start auf Punkt j, Ende interpoliert
            dur = _time_at_window_end(t, d, d[j] + target) - t[j]
            if best is None or dur < best[0]:
                best = (dur, d[j])
    return best


def compute_best_efforts(
    track: ResolvedTrack,
    targets: Iterable[int] = TARGET_DISTANCES_M,
    max_speed_mps: float = MAX_SEGMENT_SPEED_MPS,
) -> dict[int, Effort]:
    """Schnellster zusammenhängender Abschnitt je Zieldistanz; fehlt der Schlüssel: keiner."""
    if len(track.times) < 2:
        return {}
    sections = split_sections(track.times, track.distances, max_speed_mps)
    results: dict[int, Effort] = {}
    base = 0.0  # Länge der vorherigen Sektionen, für start_offset_m
    offsets: list[float] = []
    for _, d in sections:
        offsets.append(base)
        base += d[-1] - d[0]
    for target in targets:
        best: Effort | None = None
        for (t, d), sec_base in zip(sections, offsets, strict=True):
            found = _best_in_section(t, d, float(target))
            if found is None:
                continue
            dur, start = found
            if dur <= 0:
                continue
            if best is None or dur < best.duration_s:
                best = Effort(target, dur, sec_base + (start - d[0]))
        if best is not None:
            results[target] = best
    return results


def analyze_points(points: Iterable[TrackPoint]) -> tuple[ResolvedTrack, dict[int, Effort]]:
    track = resolve_track(points)
    return track, compute_best_efforts(track)


def pace_s_per_km(duration_s: float, distance_m: float) -> float:
    return duration_s / (distance_m / 1000.0)

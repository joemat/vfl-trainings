"""Computation of the fastest contiguous segments (best times) from track data.

Pure functions with no database, Garmin or FIT dependency. Details: docs/best-efforts.md.

Units: time in seconds (float), distance in meters (float).
"""

from __future__ import annotations

import math
from bisect import bisect_left, bisect_right
from collections.abc import Iterable, Sequence
from dataclasses import dataclass, field

ALGORITHM_VERSION = 1
TARGET_DISTANCES_M: tuple[int, ...] = (1000, 5000, 10000, 20000)

# Segments (between two consecutive points) faster than 12.5 m/s (~1:20 min/km)
# count as a GPS/data jump. World-record sprint peaks are below that for only <10 s; over
# a recording-interval length in an endurance run this is unattainable.
MAX_SEGMENT_SPEED_MPS = 12.5
# Minimum share of points that must have distance values (or coordinates).
MIN_COVERAGE = 0.8
# Longest run of consecutive points with too-high cumulative distance treated as a spike.
MAX_SPIKE_RUN = 5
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
    start_offset_m: float  # distance from the start of the activity at which the segment starts


@dataclass(slots=True)
class ResolvedTrack:
    """Cleaned series: strictly increasing time, non-decreasing cumulative distance."""

    times: list[float] = field(default_factory=list)
    distances: list[float] = field(default_factory=list)
    method: str = "none"  # "recorded" | "haversine" | "none"
    dropped: int = 0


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


def _append_monotonic(result: ResolvedTrack, t: float, d: float) -> None:
    """Appends a point; a decreasing distance either discards it or the preceding spike.

    If the new distance is below the last kept ones but consistent with the point before
    them, those (at most MAX_SPIKE_RUN) points were upward spikes and are removed.
    Otherwise the new point is the outlier and is discarded.
    """
    dists = result.distances
    if dists and d < dists[-1]:
        k = 0
        while k < len(dists) and dists[-1 - k] > d:
            k += 1
        if k > MAX_SPIKE_RUN:
            return
        del dists[len(dists) - k :]
        del result.times[len(result.times) - k :]
    result.times.append(t)
    dists.append(d)


def resolve_track(points: Iterable[TrackPoint]) -> ResolvedTrack:
    """Cleans raw points and determines the cumulative distance.

    1. Points without finite time or with non-increasing time (duplicates, backward jumps)
       are discarded.
    2. If >= 80 % of the points have a cumulative distance, it is used ("recorded");
       points with missing distance and short upward spikes (a distance far above both
       neighbours) are discarded, as are points with a decreasing distance.
    3. Otherwise, if >= 80 % have valid coordinates, the distance is computed as the sum of
       the haversine distances of consecutive points ("haversine").
    4. Otherwise the activity cannot be analyzed.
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
        for p in ordered:
            d = p.distance_m
            if not _finite(d) or d < 0:  # type: ignore[operator]
                continue
            _append_monotonic(result, p.time_s, d)  # type: ignore[arg-type]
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
    """Splits the series at implausible segments (speed > max_speed_mps).

    No section may span such a spot; the distance of the jump does not count.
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
    """Time at distance s; on a distance plateau (standstill) the latest time."""
    idx = min(max(bisect_right(d, s + _EPS) - 1, 0), len(d) - 2)
    if abs(d[idx] - s) <= _EPS or s <= d[idx]:
        return t[idx]
    span = d[idx + 1] - d[idx]
    if span <= 0:
        return t[idx + 1]
    frac = min(max((s - d[idx]) / span, 0.0), 1.0)
    return t[idx] + frac * (t[idx + 1] - t[idx])


def _time_at_window_end(t: Sequence[float], d: Sequence[float], e: float) -> float:
    """Time at distance e; on a distance plateau (standstill) the earliest time."""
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
    """Shortest duration and start distance of a window of exactly `target` meters in a section.

    Time is piecewise linear in the window position; the minimum therefore lies where the
    window start or end is on a track point. Both cases are checked.
    """
    if d[-1] - d[0] < target - _EPS:
        return None
    best: tuple[float, float] | None = None
    for j in range(len(d)):
        if d[j] - d[0] >= target - _EPS:  # end on point j, start interpolated
            start = max(d[j] - target, d[0])
            dur = t[j] - _time_at_window_start(t, d, start)
            if best is None or dur < best[0]:
                best = (dur, start)
        if d[-1] - d[j] >= target - _EPS:  # start on point j, end interpolated
            dur = _time_at_window_end(t, d, d[j] + target) - t[j]
            if best is None or dur < best[0]:
                best = (dur, d[j])
    return best


def compute_best_efforts(
    track: ResolvedTrack,
    targets: Iterable[int] = TARGET_DISTANCES_M,
    max_speed_mps: float = MAX_SEGMENT_SPEED_MPS,
) -> dict[int, Effort]:
    """Fastest contiguous segment per target distance; if the key is missing: none."""
    if len(track.times) < 2:
        return {}
    sections = split_sections(track.times, track.distances, max_speed_mps)
    results: dict[int, Effort] = {}
    base = 0.0  # length of the previous sections, for start_offset_m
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

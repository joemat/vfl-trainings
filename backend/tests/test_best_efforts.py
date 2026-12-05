import math
import zlib

import pytest

from app.analysis import track_codec
from app.analysis.best_efforts import (
    TrackPoint,
    analyze_points,
    compute_best_efforts,
    pace_s_per_km,
    resolve_track,
    split_sections,
)


def steady(speed: float, total_m: float, step_s: float = 1.0, t0: float = 0.0) -> list[TrackPoint]:
    n = int(total_m / (speed * step_s))
    return [TrackPoint(t0 + i * step_s, i * speed * step_s) for i in range(n + 1)]


def test_constant_pace_all_distances():
    _, efforts = analyze_points(steady(4.0, 25_000))
    assert efforts[1000].duration_s == pytest.approx(250.0)
    assert efforts[5000].duration_s == pytest.approx(1250.0)
    assert efforts[10000].duration_s == pytest.approx(2500.0)
    assert efforts[20000].duration_s == pytest.approx(5000.0)


def test_interpolates_between_sparse_points():
    # Points only every 30 s / 120 m: 1000 m lies between two points.
    _, efforts = analyze_points(steady(4.0, 3000, step_s=30))
    assert efforts[1000].duration_s == pytest.approx(250.0)


def test_sliding_window_finds_fast_part_not_aligned_to_km():
    pts = [TrackPoint(i * 1.0, i * 3.0) for i in range(0, 501)]  # 0-1500 m at 3 m/s
    t_end = pts[-1].time_s
    d_end = pts[-1].distance_m
    pts += [TrackPoint(t_end + i, d_end + i * 5.0) for i in range(1, 201)]  # 1000 m at 5 m/s
    pts += [TrackPoint(pts[-1].time_s + i, pts[-1].distance_m + 3.0 * i) for i in range(1, 301)]
    _, efforts = analyze_points(pts)
    assert efforts[1000].duration_s == pytest.approx(200.0)
    assert efforts[1000].start_offset_m == pytest.approx(1500.0)


def test_start_offset_in_second_section_after_jump():
    pts = [TrackPoint(i * 1.0, i * 3.0) for i in range(0, 501)]  # 1500 m at 3 m/s
    t, d = pts[-1].time_s, pts[-1].distance_m
    pts += [TrackPoint(t + 1 + i, d + 5000.0 + i * 5.0) for i in range(0, 201)]  # jump, 1000 m
    pts += [TrackPoint(pts[-1].time_s + i, pts[-1].distance_m + 3.0 * i) for i in range(1, 101)]
    _, efforts = analyze_points(pts)
    assert efforts[1000].duration_s == pytest.approx(200.0)
    assert efforts[1000].start_offset_m == pytest.approx(1500.0)  # the jump distance is skipped


def test_early_distance_spike_does_not_discard_the_track():
    pts = steady(4.0, 2000)
    pts[1] = TrackPoint(pts[1].time_s, 50_000.0)
    pts[2] = TrackPoint(pts[2].time_s, 50_010.0)
    track, efforts = analyze_points(pts)
    assert track.method == "recorded" and len(track.times) == len(pts) - 2
    assert efforts[1000].duration_s == pytest.approx(250.0)


def test_pause_is_not_included_when_window_can_avoid_it():
    pts = steady(4.0, 1000)  # 250 s
    t, d = pts[-1].time_s, pts[-1].distance_m
    pts += [TrackPoint(t + 60, d)]  # 60 s Stillstand
    pts += [TrackPoint(t + 60 + i, d + 4.0 * i) for i in range(1, 501)]
    _, efforts = analyze_points(pts)
    assert efforts[1000].duration_s == pytest.approx(250.0)


def test_elapsed_time_includes_pause_inside_window():
    pts = steady(4.0, 500)
    t, d = pts[-1].time_s, pts[-1].distance_m
    pts += [TrackPoint(t + 60, d)]
    pts += [TrackPoint(t + 60 + i, d + 4.0 * i) for i in range(1, 126)]
    _, efforts = analyze_points(pts)
    assert efforts[1000].duration_s == pytest.approx(125 + 60 + 125)


def test_invalid_points_are_dropped():
    pts = [
        TrackPoint(0, 0),
        TrackPoint(1, 4),
        TrackPoint(1, 4),  # doppelter Zeitstempel
        TrackPoint(None, 10),
        TrackPoint(float("nan"), 12),
        TrackPoint(0.5, 2),  # time goes backwards
        TrackPoint(2, None),  # Distanz fehlt
        TrackPoint(3, 12),
        TrackPoint(4, 8),  # distance decreases
        TrackPoint(5, float("inf")),
    ] + [TrackPoint(5 + i, 12 + 4.0 * i) for i in range(1, 300)]
    track = resolve_track(pts)
    assert track.method == "recorded"
    assert track.times == sorted(set(track.times))
    assert all(b >= a for a, b in zip(track.distances, track.distances[1:], strict=False))
    assert track.dropped == 7
    assert compute_best_efforts(track)[1000].duration_s == pytest.approx(250.0)


def test_gps_jump_cannot_create_unrealistic_best_effort():
    first = steady(3.0, 2400)
    t, d = first[-1].time_s, first[-1].distance_m
    jump = [TrackPoint(t + 1, d + 2000.0)]  # +2 km in 1 s
    second = [TrackPoint(t + 1 + i, d + 2000.0 + 3.0 * i) for i in range(1, 801)]
    track, efforts = analyze_points(first + jump + second)
    assert efforts[1000].duration_s == pytest.approx(1000 / 3.0)
    # Without jump detection 5 km in ~8 min would be possible; split, there is no 5 km best time.
    assert 5000 not in efforts
    assert len(split_sections(track.times, track.distances)) == 2


def test_superhuman_speed_everywhere_yields_nothing():
    _, efforts = analyze_points(steady(20.0, 3000))
    assert efforts == {}


def test_haversine_fallback_without_recorded_distance():
    # Entlang eines Meridians: 1 Grad Breite ~ 111,195 km.
    step_deg = 4.0 / 111_195.0
    pts = [TrackPoint(float(i), None, 48.0 + i * step_deg, 11.0) for i in range(0, 1500)]
    track, efforts = analyze_points(pts)
    assert track.method == "haversine"
    assert efforts[1000].duration_s == pytest.approx(250.0, rel=2e-3)


def test_no_usable_track_data():
    assert analyze_points([])[1] == {}
    assert analyze_points([TrackPoint(0, 0)])[1] == {}
    assert analyze_points([TrackPoint(float(i)) for i in range(100)])[1] == {}
    assert analyze_points([TrackPoint(float(i), None, 95.0, 0.0) for i in range(100)])[1] == {}


def test_activity_shorter_than_target_has_no_effort_for_that_distance():
    _, efforts = analyze_points(steady(4.0, 4_990))
    assert set(efforts) == {1000}


def test_exact_target_distance_is_accepted():
    _, efforts = analyze_points(steady(4.0, 5000))
    assert efforts[5000].duration_s == pytest.approx(1250.0)


def test_pace_and_rounding_helpers():
    assert pace_s_per_km(1250.0, 5000) == pytest.approx(250.0)
    assert math.isclose(pace_s_per_km(250.0, 1000), 250.0)


def test_track_codec_roundtrip_and_limits():
    t = [1000.0, 1001.0, 1002.5]
    d = [0.0, 3.5, 8.0]
    t2, d2 = track_codec.decode(track_codec.encode(t, d))
    assert t2 == [0.0, 1.0, 2.5] and d2 == d
    with pytest.raises(ValueError):
        track_codec.decode(zlib.compress(b"abc"))

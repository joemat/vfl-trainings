# Best-efforts algorithm

Implementation: `backend/app/analysis/best_efforts.py` (pure functions, `ALGORITHM_VERSION = 1`).

## Units and definition

- Time in seconds, distance in meters. Targets: 1000, 5000, 10000, 20000 m.
- **Time = elapsed time** between the start and end of the section (including pauses/standstill).
- Pace = time / distance in s/km, displayed as `m:ss min/km`.
- Rounding: milliseconds internally (`duration_ms`); displayed rounded to whole seconds (half up). Pace is computed from the unrounded time and then rounded.

## Procedure

1. **Cleaning** (`resolve_track`): points without a valid time, duplicate/backward-jumping timestamps, and non-finite values are discarded; cumulative distance is made monotonic (a short run of up to 5 points with a distance far above the following, consistent points is treated as a spike and removed; any other decreasing point is dropped). If cumulative distance is present for ≥ 80 % of the points, it is used (mode `recorded`); otherwise, given enough coordinates, the haversine sum is used (mode `haversine`, Earth radius 6,371,008.8 m). Otherwise: no best effort.
2. **Jump detection** (`split_sections`): segments with > 12.5 m/s are treated as a GPS/data jump. The series is split into sections there; windows must not span a jump. In `recorded` mode the skipped distance is conservatively lost.
3. **Sliding distance window**: for each start point (vertex) and each end point, the time at the point "distance + target" or "distance − target" is **linearly interpolated** so that exactly the target distance is covered. During standstill (distance plateau) the start is set as late and the end as early as possible.
4. The minimum per target for each activity is stored as `best_efforts`; the best effort in the period is the minimum across all activities (on a tie, the more recent one).

## Limitations

- Activities shorter than the target distance or without sufficient track data yield no best effort for that distance.
- No smoothing of GPS noise; haversine underestimates curves/elevation gain.
- Periods (365 days, previous year) are UTC-based.
- If the algorithm changes, `ALGORITHM_VERSION` is incremented.

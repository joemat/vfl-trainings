"""Anbieterneutrale Aufnahme von Aktivitäten: Speichern, Bestzeiten berechnen, deduplizieren."""

import uuid
from collections.abc import Sequence
from dataclasses import dataclass
from datetime import datetime, timedelta
from typing import Literal

from sqlalchemy import select
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session

from app.analysis import track_codec
from app.analysis.activity_types import is_running
from app.analysis.best_efforts import ALGORITHM_VERSION, TrackPoint, analyze_points
from app.db.models import Activity, ActivityTrack, BestEffort

Outcome = Literal["imported", "no_track", "duplicate", "not_running"]
_DEDUP_START_TOLERANCE = timedelta(seconds=5)
_DEDUP_DISTANCE_TOLERANCE = 0.02


@dataclass(frozen=True, slots=True)
class IngestResult:
    outcome: Outcome
    activity_id: uuid.UUID | None = None


def existing_external_ids(db: Session, user_id: uuid.UUID, ids: Sequence[str]) -> set[str]:
    if not ids:
        return set()
    rows = db.scalars(
        select(Activity.external_id).where(
            Activity.user_id == user_id, Activity.external_id.in_(list(ids))
        )
    )
    return set(rows)


def _is_cross_source_duplicate(
    db: Session, user_id: uuid.UUID, start: datetime, distance_m: float
) -> bool:
    candidates = db.scalars(
        select(Activity).where(
            Activity.user_id == user_id,
            Activity.start_time >= start - _DEDUP_START_TOLERANCE,
            Activity.start_time <= start + _DEDUP_START_TOLERANCE,
        )
    )
    return any(
        abs(a.distance_m - distance_m) <= _DEDUP_DISTANCE_TOLERANCE * max(distance_m, 1.0)
        for a in candidates
    )


def ingest_activity(
    db: Session,
    user_id: uuid.UUID,
    *,
    source: str,
    external_id: str,
    activity_type: str,
    start_time: datetime,
    duration_s: float,
    distance_m: float,
    points: Sequence[TrackPoint],
) -> IngestResult:
    if not is_running(activity_type):
        return IngestResult("not_running")
    if existing_external_ids(db, user_id, [external_id]) or _is_cross_source_duplicate(
        db, user_id, start_time, distance_m
    ):
        return IngestResult("duplicate")

    track, efforts = analyze_points(points)
    has_track = track.method != "none"
    activity = Activity(
        user_id=user_id,
        source=source,
        external_id=external_id,
        activity_type=activity_type,
        start_time=start_time,
        duration_s=duration_s,
        distance_m=distance_m,
        import_status="imported" if has_track else "no_track",
    )
    try:
        with db.begin_nested():
            db.add(activity)
            db.flush()
            if has_track:
                db.add(
                    ActivityTrack(
                        activity_id=activity.id,
                        user_id=user_id,
                        point_count=len(track.times),
                        format_version=track_codec.FORMAT_VERSION,
                        data=track_codec.encode(track.times, track.distances),
                    )
                )
            for effort in efforts.values():
                db.add(
                    BestEffort(
                        user_id=user_id,
                        activity_id=activity.id,
                        target_distance_m=effort.target_m,
                        duration_ms=round(effort.duration_s * 1000),
                        start_offset_m=effort.start_offset_m,
                        algorithm_version=ALGORITHM_VERSION,
                    )
                )
    except IntegrityError:
        return IngestResult("duplicate")
    db.commit()
    return IngestResult("imported" if has_track else "no_track", activity.id)

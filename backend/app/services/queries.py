"""Read-only queries. Every query filters strictly on user_id."""

import uuid
from dataclasses import dataclass

from sqlalchemy import func, select
from sqlalchemy.orm import Session

from app.analysis.best_efforts import TARGET_DISTANCES_M, pace_s_per_km
from app.db.models import Activity, BestEffort
from app.services.periods import Period


@dataclass(frozen=True, slots=True)
class EffortView:
    target_distance_m: int
    duration_s: float
    pace_s_per_km: float
    start_offset_m: float
    activity: Activity


def best_efforts_for_period(
    db: Session, user_id: uuid.UUID, period: Period
) -> dict[int, EffortView | None]:
    """Fastest best time per target distance across all activities in the period."""
    result: dict[int, EffortView | None] = {}
    for target in TARGET_DISTANCES_M:
        row = db.execute(
            select(BestEffort, Activity)
            .join(Activity, Activity.id == BestEffort.activity_id)
            .where(
                BestEffort.user_id == user_id,
                Activity.user_id == user_id,
                BestEffort.target_distance_m == target,
                Activity.start_time >= period.start,
                Activity.start_time < period.end,
            )
            .order_by(BestEffort.duration_ms.asc(), Activity.start_time.desc())
            .limit(1)
        ).first()
        if row is None:
            result[target] = None
            continue
        effort, activity = row
        duration_s = effort.duration_ms / 1000.0
        result[target] = EffortView(
            target, duration_s, pace_s_per_km(duration_s, target), effort.start_offset_m, activity
        )
    return result


def list_activities(
    db: Session, user_id: uuid.UUID, limit: int, offset: int
) -> tuple[int, list[Activity]]:
    total = db.scalar(select(func.count()).select_from(Activity).where(Activity.user_id == user_id))
    rows = db.scalars(
        select(Activity)
        .where(Activity.user_id == user_id)
        .order_by(Activity.start_time.desc())
        .limit(limit)
        .offset(offset)
    ).all()
    return total or 0, list(rows)


def get_activity(db: Session, user_id: uuid.UUID, activity_id: uuid.UUID) -> Activity | None:
    return db.scalar(
        select(Activity).where(Activity.id == activity_id, Activity.user_id == user_id)
    )


def efforts_of_activity(
    db: Session, user_id: uuid.UUID, activity_id: uuid.UUID
) -> list[BestEffort]:
    return list(
        db.scalars(
            select(BestEffort)
            .where(BestEffort.user_id == user_id, BestEffort.activity_id == activity_id)
            .order_by(BestEffort.target_distance_m)
        )
    )

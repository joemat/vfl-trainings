import uuid

from sqlalchemy import delete
from sqlalchemy.orm import Session

from app.db.models import (
    Activity,
    ActivityTrack,
    AuthSession,
    BestEffort,
    ProviderConnection,
    SyncJob,
    User,
)


def delete_imported_data(db: Session, user_id: uuid.UUID) -> None:
    """Deletes activities, tracks, best times and jobs; account and Garmin connection remain."""
    for model in (BestEffort, ActivityTrack, Activity, SyncJob):
        db.execute(delete(model).where(model.user_id == user_id))
    db.commit()


def delete_account(db: Session, user_id: uuid.UUID) -> None:
    for model in (BestEffort, ActivityTrack, Activity, SyncJob, ProviderConnection, AuthSession):
        db.execute(delete(model).where(model.user_id == user_id))
    db.execute(delete(User).where(User.id == user_id))
    db.commit()

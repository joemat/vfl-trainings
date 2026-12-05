"""Data model. Every user-related record carries a user_id (FK, ON DELETE CASCADE)."""

import uuid
from datetime import datetime

from sqlalchemy import (
    CheckConstraint,
    Float,
    ForeignKey,
    Index,
    Integer,
    LargeBinary,
    String,
    UniqueConstraint,
    Uuid,
    text,
)
from sqlalchemy.orm import Mapped, mapped_column

from app.db.base import Base, UTCDateTime, new_id, utcnow


class User(Base):
    __tablename__ = "users"

    id: Mapped[uuid.UUID] = mapped_column(Uuid, primary_key=True, default=new_id)
    email: Mapped[str] = mapped_column(String(320), unique=True)
    password_hash: Mapped[str] = mapped_column(String(255))
    created_at: Mapped[datetime] = mapped_column(UTCDateTime, default=utcnow)


class AuthSession(Base):
    """Server-side session; the cookie contains only a random token (stored here as SHA-256)."""

    __tablename__ = "auth_sessions"

    id: Mapped[uuid.UUID] = mapped_column(Uuid, primary_key=True, default=new_id)
    user_id: Mapped[uuid.UUID] = mapped_column(
        ForeignKey("users.id", ondelete="CASCADE"), index=True
    )
    token_hash: Mapped[str] = mapped_column(String(64), unique=True)
    csrf_token: Mapped[str] = mapped_column(String(64))
    created_at: Mapped[datetime] = mapped_column(UTCDateTime, default=utcnow)
    expires_at: Mapped[datetime] = mapped_column(UTCDateTime)


class ProviderConnection(Base):
    """Connection to an activity provider. Tokens/MFA state are stored encrypted only."""

    __tablename__ = "provider_connections"
    __table_args__ = (
        UniqueConstraint("user_id", "provider"),
        CheckConstraint("status IN ('connected','mfa_pending','error')", name="status"),
    )

    id: Mapped[uuid.UUID] = mapped_column(Uuid, primary_key=True, default=new_id)
    user_id: Mapped[uuid.UUID] = mapped_column(ForeignKey("users.id", ondelete="CASCADE"))
    provider: Mapped[str] = mapped_column(String(32))
    status: Mapped[str] = mapped_column(String(16))
    encrypted_tokens: Mapped[bytes | None] = mapped_column(LargeBinary, nullable=True)
    encrypted_mfa_state: Mapped[bytes | None] = mapped_column(LargeBinary, nullable=True)
    mfa_expires_at: Mapped[datetime | None] = mapped_column(UTCDateTime, nullable=True)
    last_error_code: Mapped[str | None] = mapped_column(String(32), nullable=True)
    connected_at: Mapped[datetime | None] = mapped_column(UTCDateTime, nullable=True)
    last_synced_at: Mapped[datetime | None] = mapped_column(UTCDateTime, nullable=True)
    updated_at: Mapped[datetime] = mapped_column(UTCDateTime, default=utcnow, onupdate=utcnow)


class Activity(Base):
    __tablename__ = "activities"
    __table_args__ = (
        UniqueConstraint("user_id", "external_id"),
        Index("ix_activities_user_id_start_time", "user_id", "start_time"),
        CheckConstraint("source IN ('garmin','fit_import')", name="source"),
        CheckConstraint("import_status IN ('imported','no_track')", name="import_status"),
    )

    id: Mapped[uuid.UUID] = mapped_column(Uuid, primary_key=True, default=new_id)
    user_id: Mapped[uuid.UUID] = mapped_column(ForeignKey("users.id", ondelete="CASCADE"))
    source: Mapped[str] = mapped_column(String(16))
    external_id: Mapped[str] = mapped_column(String(64))
    activity_type: Mapped[str] = mapped_column(String(32))
    start_time: Mapped[datetime] = mapped_column(UTCDateTime)
    duration_s: Mapped[float] = mapped_column(Float)
    distance_m: Mapped[float] = mapped_column(Float)
    import_status: Mapped[str] = mapped_column(String(16))
    created_at: Mapped[datetime] = mapped_column(UTCDateTime, default=utcnow)
    updated_at: Mapped[datetime] = mapped_column(UTCDateTime, default=utcnow, onupdate=utcnow)


class ActivityTrack(Base):
    """Compressed time/distance series per activity (instead of one row per track point).

    Rationale: an activity has 1,000-20,000 points; as rows this would be needlessly expensive
    for analysis. Only cumulative distance and time are stored, no GPS coordinates
    (data minimization). For the format see app/analysis/track_codec.py.
    """

    __tablename__ = "activity_tracks"

    activity_id: Mapped[uuid.UUID] = mapped_column(
        ForeignKey("activities.id", ondelete="CASCADE"), primary_key=True
    )
    user_id: Mapped[uuid.UUID] = mapped_column(
        ForeignKey("users.id", ondelete="CASCADE"), index=True
    )
    point_count: Mapped[int] = mapped_column(Integer)
    format_version: Mapped[int] = mapped_column(Integer, default=1)
    data: Mapped[bytes] = mapped_column(LargeBinary)


class BestEffort(Base):
    """Fastest segment per activity and target distance (materialized at import)."""

    __tablename__ = "best_efforts"
    __table_args__ = (
        UniqueConstraint("activity_id", "target_distance_m"),
        Index(
            "ix_best_efforts_user_distance_duration", "user_id", "target_distance_m", "duration_ms"
        ),
    )

    id: Mapped[uuid.UUID] = mapped_column(Uuid, primary_key=True, default=new_id)
    user_id: Mapped[uuid.UUID] = mapped_column(ForeignKey("users.id", ondelete="CASCADE"))
    activity_id: Mapped[uuid.UUID] = mapped_column(
        ForeignKey("activities.id", ondelete="CASCADE"), index=True
    )
    target_distance_m: Mapped[int] = mapped_column(Integer)
    duration_ms: Mapped[int] = mapped_column(Integer)
    start_offset_m: Mapped[float] = mapped_column(Float)
    algorithm_version: Mapped[int] = mapped_column(Integer)


class SyncJob(Base):
    __tablename__ = "sync_jobs"
    __table_args__ = (
        Index("ix_sync_jobs_user_id_created_at", "user_id", "created_at"),
        # At most one active Garmin sync per user (race-free).
        Index(
            "uq_sync_jobs_active_garmin_sync",
            "user_id",
            unique=True,
            sqlite_where=text("kind = 'garmin_sync' AND status IN ('queued','running')"),
            postgresql_where=text("kind = 'garmin_sync' AND status IN ('queued','running')"),
        ),
        CheckConstraint("kind IN ('garmin_sync','fit_import')", name="kind"),
        CheckConstraint("status IN ('queued','running','succeeded','failed')", name="status"),
    )

    id: Mapped[uuid.UUID] = mapped_column(Uuid, primary_key=True, default=new_id)
    user_id: Mapped[uuid.UUID] = mapped_column(ForeignKey("users.id", ondelete="CASCADE"))
    kind: Mapped[str] = mapped_column(String(16))
    status: Mapped[str] = mapped_column(String(16), default="queued")
    # Uploaded file until processed; set to NULL afterwards.
    payload: Mapped[bytes | None] = mapped_column(LargeBinary, nullable=True)
    payload_name: Mapped[str | None] = mapped_column(String(100), nullable=True)
    error_code: Mapped[str | None] = mapped_column(String(32), nullable=True)
    message: Mapped[str | None] = mapped_column(String(300), nullable=True)
    activities_found: Mapped[int] = mapped_column(Integer, default=0)
    activities_imported: Mapped[int] = mapped_column(Integer, default=0)
    activities_skipped: Mapped[int] = mapped_column(Integer, default=0)
    created_at: Mapped[datetime] = mapped_column(UTCDateTime, default=utcnow)
    started_at: Mapped[datetime | None] = mapped_column(UTCDateTime, nullable=True)
    finished_at: Mapped[datetime | None] = mapped_column(UTCDateTime, nullable=True)

"""Creating and running background jobs (Garmin sync, FIT import)."""

import hashlib
import logging
import random
import time
import uuid
from collections.abc import Callable
from datetime import timedelta
from functools import partial
from typing import TypeVar

from celery.exceptions import SoftTimeLimitExceeded
from sqlalchemy import select, update
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session, sessionmaker

from app.analysis.activity_types import is_running
from app.config import Settings
from app.db.base import utcnow
from app.db.models import SyncJob
from app.fit.parser import FitParseError, parse_fit
from app.providers.base import ERROR_MESSAGES, ActivityProvider, ProviderError
from app.security.crypto import TokenCipher
from app.services import connections
from app.services.ingestion import existing_external_ids, ingest_activity
from app.services.periods import sync_window
from app.worker.dispatch import JobDispatcher

logger = logging.getLogger(__name__)
T = TypeVar("T")
ACTIVE = ("queued", "running")
# Celery limits (see worker/celery_app.py). A running job older than the hard limit has
# lost its worker; a queued job that was never picked up for much longer is lost as well.
TASK_SOFT_TIME_LIMIT_S = 25 * 60
TASK_TIME_LIMIT_S = 30 * 60
RUNNING_STALE_AFTER = timedelta(seconds=TASK_TIME_LIMIT_S)
QUEUED_STALE_AFTER = timedelta(minutes=45)


class JobAlreadyActiveError(Exception):
    pass


def create_job(
    db: Session,
    user_id: uuid.UUID,
    kind: str,
    payload: bytes | None = None,
    payload_name: str | None = None,
) -> SyncJob:
    if kind == "garmin_sync":
        reap_stale_jobs(db, user_id)
    job = SyncJob(user_id=user_id, kind=kind, payload=payload, payload_name=payload_name)
    db.add(job)
    try:
        db.commit()
    except IntegrityError:  # partial unique index: one active sync per user
        db.rollback()
        raise JobAlreadyActiveError from None
    return job


def reap_stale_jobs(db: Session, user_id: uuid.UUID | None = None) -> int:
    """Marks jobs whose worker is gone as failed, so they no longer block new ones."""
    now = utcnow()
    count = 0
    for status, column, age in (
        ("running", SyncJob.started_at, RUNNING_STALE_AFTER),
        ("queued", SyncJob.created_at, QUEUED_STALE_AFTER),
    ):
        stmt = (
            update(SyncJob)
            .where(SyncJob.status == status, column < now - age)
            .values(
                status="failed",
                error_code="interrupted",
                message=ERROR_MESSAGES["interrupted"],
                finished_at=now,
                payload=None,
            )
        )
        if user_id is not None:
            stmt = stmt.where(SyncJob.user_id == user_id)
        count += db.execute(stmt).rowcount  # type: ignore[attr-defined]
    db.commit()
    return count


def enqueue(db: Session, job: SyncJob, dispatcher: JobDispatcher) -> SyncJob:
    try:
        dispatcher.enqueue(job.id)
    except Exception:  # noqa: BLE001 - Broker unreachable
        fail_job(db, job, "unavailable", "Background processing is currently unavailable.")
    db.refresh(job)
    return job


def get_job(db: Session, user_id: uuid.UUID, job_id: uuid.UUID) -> SyncJob | None:
    return db.scalar(select(SyncJob).where(SyncJob.id == job_id, SyncJob.user_id == user_id))


def list_jobs(db: Session, user_id: uuid.UUID, limit: int = 20) -> list[SyncJob]:
    return list(
        db.scalars(
            select(SyncJob)
            .where(SyncJob.user_id == user_id)
            .order_by(SyncJob.created_at.desc())
            .limit(limit)
        )
    )


def fail_job(db: Session, job: SyncJob, code: str, message: str | None = None) -> None:
    job.status = "failed"
    job.error_code = code
    job.message = message or ERROR_MESSAGES.get(code, ERROR_MESSAGES["internal"])
    job.finished_at = utcnow()
    job.payload = None
    db.commit()


def with_backoff(
    fn: Callable[[], T],
    *,
    attempts: int,
    base_seconds: float,
    sleep: Callable[[float], None] = time.sleep,
) -> T:
    """Retries only transient errors ('unavailable') with exponential backoff + jitter.

    Rate limits and authentication errors are never retried.
    """
    for attempt in range(attempts):
        try:
            return fn()
        except ProviderError as exc:
            if exc.code != "unavailable" or attempt == attempts - 1:
                raise
            sleep(base_seconds * (2**attempt) * (1 + random.random() * 0.25))  # noqa: S311
    raise AssertionError("unreachable")


def run_job(
    session_factory: sessionmaker[Session],
    job_id: uuid.UUID,
    *,
    provider: ActivityProvider,
    cipher: TokenCipher,
    settings: Settings,
    sleep: Callable[[float], None] = time.sleep,
) -> None:
    with session_factory() as db:
        job = db.get(SyncJob, job_id)
        if job is None:
            return
        if job.status == "running":
            # Redelivery after a worker died (acks_late): only a job past the time limit is dead.
            if job.started_at is not None and job.started_at < utcnow() - RUNNING_STALE_AFTER:
                _fail_safely(db, job_id, "interrupted")
            return
        claimed = db.execute(
            update(SyncJob)
            .where(SyncJob.id == job_id, SyncJob.status == "queued")
            .values(status="running", started_at=utcnow())
        )
        db.commit()
        if claimed.rowcount != 1:  # type: ignore[attr-defined]
            return
        db.refresh(job)
        try:
            if job.kind == "garmin_sync":
                _run_garmin_sync(db, job, provider, cipher, settings, sleep)
            else:
                _run_fit_import(db, job)
        except ProviderError as exc:
            _fail_safely(db, job_id, exc.code)
        except SoftTimeLimitExceeded:
            _fail_safely(db, job_id, "interrupted")
        except Exception as exc:  # noqa: BLE001
            logger.error("Job %s failed: %s", job_id, type(exc).__name__)
            _fail_safely(db, job_id, "internal")


def _fail_safely(db: Session, job_id: uuid.UUID, code: str) -> None:
    """Marks the job as failed; never raises (the rows may be gone after a deletion)."""
    try:
        db.rollback()
        job = db.get(SyncJob, job_id)
        if job is not None and job.status in ACTIVE:
            fail_job(db, job, code)
    except Exception as exc:  # noqa: BLE001
        db.rollback()
        logger.error("Job %s could not be marked as failed: %s", job_id, type(exc).__name__)


def _finish(db: Session, job: SyncJob, message: str | None = None) -> None:
    job.status = "succeeded"
    job.message = message
    job.finished_at = utcnow()
    job.payload = None
    db.commit()


def _run_fit_import(db: Session, job: SyncJob) -> None:
    data = job.payload or b""
    try:
        parsed = parse_fit(data)
    except FitParseError as exc:
        fail_job(db, job, "invalid_file", str(exc))
        return
    job.activities_found = 1
    if not is_running(parsed.activity_type):
        fail_job(db, job, "not_running", "The file contains no running activity.")
        return
    result = ingest_activity(
        db,
        job.user_id,
        source="fit_import",
        external_id="fit:" + hashlib.sha256(data).hexdigest()[:40],
        activity_type=parsed.activity_type,
        start_time=parsed.start_time,
        duration_s=parsed.duration_s,
        distance_m=parsed.distance_m,
        points=parsed.points,
    )
    if result.outcome == "duplicate":
        job.activities_skipped = 1
        _finish(db, job, "This activity already exists.")
    elif result.outcome == "no_track":
        job.activities_imported = 1
        _finish(db, job, "Imported, but without time/distance track data: no best times possible.")
    else:
        job.activities_imported = 1
        _finish(db, job)


def _run_garmin_sync(
    db: Session,
    job: SyncJob,
    provider: ActivityProvider,
    cipher: TokenCipher,
    settings: Settings,
    sleep: Callable[[float], None],
) -> None:
    conn = connections.get_connection(db, job.user_id)
    if conn is None or conn.status != "connected":
        fail_job(db, job, "not_connected")
        return

    def retry(fn: Callable[[], T]) -> T:
        return with_backoff(
            fn,
            attempts=settings.provider_retry_attempts,
            base_seconds=settings.provider_retry_base_seconds,
            sleep=sleep,
        )

    try:
        session = provider.open_session(connections.load_tokens(conn, cipher))
        since, until = sync_window()
        summaries = retry(lambda: session.sync_activities(since.date(), until.date()))
        runs = [s for s in summaries if is_running(s.activity_type)]
        job.activities_found = len(runs)
        known = existing_external_ids(db, job.user_id, [s.external_id for s in runs])
        todo = sorted(
            (s for s in runs if s.external_id not in known),
            key=lambda s: s.start_time,
            reverse=True,
        )
        job.activities_skipped = len(runs) - len(todo)
        limited = len(todo) > settings.sync_max_new_activities
        todo = todo[: settings.sync_max_new_activities]
        db.commit()

        for i, summary in enumerate(todo):
            if i:
                sleep(settings.sync_request_delay_seconds)  # no aggressive polling loop
            try:
                details = retry(partial(session.fetch_activity_details, summary.external_id))
            except ProviderError as exc:
                if exc.code != "invalid_file":
                    raise
                job.activities_skipped += 1
                db.commit()
                continue
            result = ingest_activity(
                db,
                job.user_id,
                source="garmin",
                external_id=summary.external_id,
                activity_type=summary.activity_type,
                start_time=summary.start_time,
                duration_s=summary.duration_s,
                distance_m=summary.distance_m,
                points=details.points,
            )
            if result.outcome in ("imported", "no_track"):
                job.activities_imported += 1
            else:
                job.activities_skipped += 1
            db.commit()
    except ProviderError as exc:
        # Partial results are kept; the error is reported clearly to the user.
        db.rollback()
        connections.mark_error(db, conn.user_id, conn.id, exc.code)
        fail_job(db, job, exc.code)
        return

    # Skipped (no-op) if the user disconnected during the run.
    connections.save_tokens(db, conn.id, job.user_id, session.export_tokens(), cipher)
    _finish(
        db,
        job,
        f"At most {settings.sync_max_new_activities} new activities were processed. "
        "Please sync again to load more."
        if limited
        else None,
    )

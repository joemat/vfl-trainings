"""Anlegen und Ausführen von Hintergrundjobs (Garmin-Sync, FIT-Import)."""

import hashlib
import logging
import random
import time
import uuid
from collections.abc import Callable
from datetime import timedelta
from functools import partial
from typing import TypeVar

from sqlalchemy import select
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

logger = logging.getLogger(__name__)
T = TypeVar("T")
ACTIVE = ("queued", "running")
STALE_AFTER = timedelta(minutes=45)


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
        active = db.scalars(
            select(SyncJob).where(
                SyncJob.user_id == user_id,
                SyncJob.kind == kind,
                SyncJob.status.in_(ACTIVE),
                SyncJob.created_at > utcnow() - STALE_AFTER,
            )
        ).first()
        if active is not None:
            raise JobAlreadyActiveError
    job = SyncJob(user_id=user_id, kind=kind, payload=payload, payload_name=payload_name)
    db.add(job)
    db.commit()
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
    """Wiederholt nur vorübergehende Fehler ('unavailable') mit exponentiellem Backoff + Jitter.

    Rate-Limits und Authentifizierungsfehler werden nie wiederholt.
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
        if job is None or job.status != "queued":
            return
        job.status = "running"
        job.started_at = utcnow()
        db.commit()
        try:
            if job.kind == "garmin_sync":
                _run_garmin_sync(db, job, provider, cipher, settings, sleep)
            else:
                _run_fit_import(db, job)
        except ProviderError as exc:
            db.rollback()
            fail_job(db, job, exc.code)
        except Exception as exc:  # noqa: BLE001
            db.rollback()
            logger.error("Job %s fehlgeschlagen: %s", job_id, type(exc).__name__)
            fail_job(db, job, "internal")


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
        fail_job(db, job, "not_running", "Die Datei enthält keine Laufaktivität.")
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
        _finish(db, job, "Diese Aktivität ist bereits vorhanden.")
    elif result.outcome == "no_track":
        job.activities_imported = 1
        _finish(db, job, "Importiert, aber ohne Zeit/Distanz-Trackdaten: keine Bestzeiten möglich.")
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
                sleep(settings.sync_request_delay_seconds)  # keine aggressive Abrufschleife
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
        # Teilergebnisse bleiben erhalten; Fehler wird dem Nutzer klar gemeldet.
        db.rollback()
        connections.mark_error(db, conn, exc.code)
        fail_job(db, job, exc.code)
        return

    connections.save_tokens(db, conn, session.export_tokens(), cipher)
    conn.last_synced_at = utcnow()
    conn.last_error_code = None
    _finish(
        db,
        job,
        f"Es wurden maximal {settings.sync_max_new_activities} neue Aktivitäten verarbeitet. "
        "Bitte erneut synchronisieren, um weitere zu laden."
        if limited
        else None,
    )

from fastapi import APIRouter, Depends, HTTPException, Response, status
from sqlalchemy.orm import Session

from app.api.deps import (
    csrf_protect,
    current_user,
    get_cipher,
    get_dispatcher,
    get_provider,
    limit,
)
from app.api.schemas import ConnectionOut, GarminConnectIn, JobOut, MfaIn
from app.config import Settings, get_settings
from app.db.base import utcnow
from app.db.models import ProviderConnection, SyncJob, User
from app.db.session import get_db
from app.providers.base import ERROR_MESSAGES, ActivityProvider
from app.security.crypto import TokenCipher
from app.services import connections, jobs
from app.worker.dispatch import JobDispatcher

router = APIRouter(prefix="/garmin", tags=["garmin"], dependencies=[Depends(csrf_protect)])


def enqueue(db: Session, job: SyncJob, dispatcher: JobDispatcher) -> SyncJob:
    try:
        dispatcher.enqueue(job.id)
    except Exception:  # noqa: BLE001 - Broker nicht erreichbar
        jobs.fail_job(
            db, job, "unavailable", "Die Hintergrundverarbeitung ist derzeit nicht verfügbar."
        )
    db.refresh(job)
    return job


def _out(conn: ProviderConnection | None) -> ConnectionOut:
    if conn is None:
        return ConnectionOut(status="disconnected")
    status_ = conn.status
    if status_ == "mfa_pending" and (
        conn.mfa_expires_at is None or conn.mfa_expires_at <= utcnow()
    ):
        return ConnectionOut(status="disconnected")
    code = conn.last_error_code
    return ConnectionOut(
        status=status_,  # type: ignore[arg-type]
        connected_at=conn.connected_at,
        last_synced_at=conn.last_synced_at,
        error_code=code,
        message=ERROR_MESSAGES.get(code) if code else None,
    )


@router.get("/status", response_model=ConnectionOut)
def get_status(user: User = Depends(current_user), db: Session = Depends(get_db)) -> ConnectionOut:
    return _out(connections.get_connection(db, user.id))


@router.post(
    "/connect",
    response_model=ConnectionOut,
    dependencies=[Depends(limit("garmin-connect", 5, 3600))],
)
def connect(
    body: GarminConnectIn,
    user: User = Depends(current_user),
    db: Session = Depends(get_db),
    provider: ActivityProvider = Depends(get_provider),
    cipher: TokenCipher = Depends(get_cipher),
    settings: Settings = Depends(get_settings),
) -> ConnectionOut:
    conn = connections.connect(
        db, user.id, body.email, body.password.get_secret_value(), provider, cipher, settings
    )
    return _out(conn)


@router.post(
    "/mfa", response_model=ConnectionOut, dependencies=[Depends(limit("garmin-mfa", 10, 600))]
)
def complete_mfa(
    body: MfaIn,
    user: User = Depends(current_user),
    db: Session = Depends(get_db),
    provider: ActivityProvider = Depends(get_provider),
    cipher: TokenCipher = Depends(get_cipher),
    settings: Settings = Depends(get_settings),
) -> ConnectionOut:
    conn = connections.complete_mfa(db, user.id, body.code, provider, cipher, settings)
    return _out(conn)


@router.post(
    "/sync",
    response_model=JobOut,
    status_code=status.HTTP_202_ACCEPTED,
    dependencies=[Depends(limit("garmin-sync", 12, 3600))],
)
def start_sync(
    user: User = Depends(current_user),
    db: Session = Depends(get_db),
    dispatcher: JobDispatcher = Depends(get_dispatcher),
) -> SyncJob:
    conn = connections.get_connection(db, user.id)
    if conn is None or conn.status != "connected":
        raise HTTPException(status.HTTP_409_CONFLICT, ERROR_MESSAGES["not_connected"])
    try:
        job = jobs.create_job(db, user.id, "garmin_sync")
    except jobs.JobAlreadyActiveError:
        raise HTTPException(
            status.HTTP_409_CONFLICT, "Eine Synchronisierung läuft bereits."
        ) from None
    return enqueue(db, job, dispatcher)


@router.delete("", status_code=status.HTTP_204_NO_CONTENT)
def disconnect(
    user: User = Depends(current_user),
    db: Session = Depends(get_db),
    provider: ActivityProvider = Depends(get_provider),
    cipher: TokenCipher = Depends(get_cipher),
) -> Response:
    connections.disconnect(db, user.id, provider, cipher)
    return Response(status_code=status.HTTP_204_NO_CONTENT)

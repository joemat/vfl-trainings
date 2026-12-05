import uuid
from typing import Literal

from fastapi import (
    APIRouter,
    Depends,
    File,
    HTTPException,
    Query,
    Request,
    Response,
    UploadFile,
    status,
)
from sqlalchemy.orm import Session

from app.analysis.best_efforts import TARGET_DISTANCES_M
from app.api.deps import csrf_protect, current_user, get_dispatcher, limit
from app.api.routes_garmin import enqueue
from app.api.schemas import (
    ActivityDetailOut,
    ActivityListOut,
    ActivityOut,
    ActivityRef,
    BestEffortsOut,
    DeleteAccountIn,
    EffortOut,
    EffortSlot,
    JobOut,
    PeriodOut,
)
from app.config import Settings, get_settings
from app.db.models import SyncJob, User
from app.db.session import get_db
from app.security.passwords import verify_password
from app.services import account, jobs, queries
from app.services.periods import resolve_period
from app.worker.dispatch import JobDispatcher

TIME_DEFINITION = (
    "Zeit = verstrichene Zeit zwischen Start und Ende des Abschnitts (inkl. Pausen im Abschnitt). "
    "Die Distanz wird zwischen Trackpunkten interpoliert."
)

protected = [Depends(csrf_protect)]
imports_router = APIRouter(prefix="/imports", tags=["imports"], dependencies=protected)
jobs_router = APIRouter(prefix="/jobs", tags=["jobs"])
activities_router = APIRouter(tags=["activities"])
account_router = APIRouter(prefix="/account", tags=["account"], dependencies=protected)


@imports_router.post(
    "/fit",
    response_model=JobOut,
    status_code=status.HTTP_202_ACCEPTED,
    dependencies=[Depends(limit("fit-import", 60, 3600))],
)
def import_fit(
    file: UploadFile = File(...),
    user: User = Depends(current_user),
    db: Session = Depends(get_db),
    dispatcher: JobDispatcher = Depends(get_dispatcher),
    settings: Settings = Depends(get_settings),
) -> SyncJob:
    data = file.file.read(settings.max_fit_upload_bytes + 1)
    if len(data) > settings.max_fit_upload_bytes:
        raise HTTPException(status.HTTP_413_REQUEST_ENTITY_TOO_LARGE, "Die Datei ist zu groß.")
    if len(data) < 14 or data[8:12] != b".FIT":
        raise HTTPException(status.HTTP_422_UNPROCESSABLE_CONTENT, "Das ist keine FIT-Datei.")
    name = (file.filename or "aktivitaet.fit").replace("\\", "/").split("/")[-1][:100]
    job = jobs.create_job(db, user.id, "fit_import", payload=data, payload_name=name)
    return enqueue(db, job, dispatcher)


@jobs_router.get("", response_model=list[JobOut])
def list_jobs(user: User = Depends(current_user), db: Session = Depends(get_db)) -> list[SyncJob]:
    return jobs.list_jobs(db, user.id)


@jobs_router.get("/{job_id}", response_model=JobOut)
def get_job(
    job_id: uuid.UUID, user: User = Depends(current_user), db: Session = Depends(get_db)
) -> SyncJob:
    job = jobs.get_job(db, user.id, job_id)
    if job is None:
        raise HTTPException(status.HTTP_404_NOT_FOUND, "Job nicht gefunden.")
    return job


@activities_router.get("/best-efforts", response_model=BestEffortsOut)
def best_efforts(
    period: Literal["last_365_days", "last_calendar_year"] = "last_365_days",
    user: User = Depends(current_user),
    db: Session = Depends(get_db),
) -> BestEffortsOut:
    p = resolve_period(period)
    views = queries.best_efforts_for_period(db, user.id, p)
    slots = []
    for target in TARGET_DISTANCES_M:
        v = views[target]
        label = f"{target // 1000} km"
        effort = None
        if v is not None:
            effort = EffortOut(
                distance_m=target,
                label=label,
                duration_s=v.duration_s,
                pace_s_per_km=v.pace_s_per_km,
                start_offset_m=v.start_offset_m,
                activity=ActivityRef.model_validate(v.activity, from_attributes=True),
            )
        slots.append(EffortSlot(distance_m=target, label=label, effort=effort))
    return BestEffortsOut(
        period=PeriodOut(key=p.key, label=p.label, start=p.start, end=p.end),
        time_definition=TIME_DEFINITION,
        results=slots,
    )


@activities_router.get("/activities", response_model=ActivityListOut)
def list_activities(
    limit_: int = Query(50, alias="limit", ge=1, le=200),
    offset: int = Query(0, ge=0),
    user: User = Depends(current_user),
    db: Session = Depends(get_db),
) -> ActivityListOut:
    total, items = queries.list_activities(db, user.id, limit_, offset)
    return ActivityListOut(
        total=total, items=[ActivityOut.model_validate(a, from_attributes=True) for a in items]
    )


@activities_router.get("/activities/{activity_id}", response_model=ActivityDetailOut)
def get_activity(
    activity_id: uuid.UUID, user: User = Depends(current_user), db: Session = Depends(get_db)
) -> ActivityDetailOut:
    activity = queries.get_activity(db, user.id, activity_id)
    if activity is None:
        raise HTTPException(status.HTTP_404_NOT_FOUND, "Aktivität nicht gefunden.")
    efforts = [
        {
            "distance_m": e.target_distance_m,
            "duration_s": e.duration_ms / 1000.0,
            "start_offset_m": e.start_offset_m,
        }
        for e in queries.efforts_of_activity(db, user.id, activity.id)
    ]
    base = ActivityOut.model_validate(activity, from_attributes=True)
    return ActivityDetailOut(**base.model_dump(), efforts=efforts)


@account_router.delete("/data", status_code=status.HTTP_204_NO_CONTENT)
def delete_data(user: User = Depends(current_user), db: Session = Depends(get_db)) -> Response:
    account.delete_imported_data(db, user.id)
    return Response(status_code=status.HTTP_204_NO_CONTENT)


@account_router.delete(
    "",
    status_code=status.HTTP_204_NO_CONTENT,
    dependencies=[Depends(limit("delete-account", 5, 3600))],
)
def delete_account(
    body: DeleteAccountIn,
    request: Request,
    user: User = Depends(current_user),
    db: Session = Depends(get_db),
    settings: Settings = Depends(get_settings),
) -> Response:
    if not verify_password(user.password_hash, body.password.get_secret_value()):
        raise HTTPException(status.HTTP_403_FORBIDDEN, "Passwort ist falsch.")
    account.delete_account(db, user.id)
    response = Response(status_code=status.HTTP_204_NO_CONTENT)
    response.delete_cookie(settings.session_cookie_name, path="/")
    return response

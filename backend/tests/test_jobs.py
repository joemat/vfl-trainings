import uuid
from datetime import timedelta

import pytest
from celery.exceptions import SoftTimeLimitExceeded
from sqlalchemy import delete

from app.db.base import utcnow
from app.db.models import ProviderConnection, SyncJob
from app.security.crypto import TokenCipher
from app.services import jobs
from tests.fakes import make_activity

PW = "my-garmin-password-123"


@pytest.fixture
def setup(client, provider, session_factory, settings):  # type: ignore[no-untyped-def]
    client.register("jobs@example.com")
    client.post("/garmin/connect", json={"email": "jobs@example.com", "password": PW})
    user_id = uuid.UUID(client.get("/auth/session").json()["user"]["id"])

    def run(job_id: uuid.UUID) -> None:
        jobs.run_job(
            session_factory,
            job_id,
            provider=provider,
            cipher=TokenCipher(settings.token_encryption_keys),
            settings=settings,
            sleep=lambda _: None,
        )

    def new_job() -> uuid.UUID:
        with session_factory() as db:
            return jobs.create_job(db, user_id, "garmin_sync").id

    def load(job_id: uuid.UUID) -> SyncJob:
        with session_factory() as db:
            job = db.get(SyncJob, job_id)
            assert job is not None
            return job

    return user_id, run, new_job, load


def test_second_active_sync_is_rejected_by_unique_index(setup, session_factory):  # type: ignore[no-untyped-def]
    user_id, _, new_job, _ = setup
    new_job()
    with session_factory() as db, pytest.raises(jobs.JobAlreadyActiveError):
        jobs.create_job(db, user_id, "garmin_sync")


def test_stale_jobs_are_reaped_and_no_longer_block(setup, session_factory):  # type: ignore[no-untyped-def]
    user_id, _, new_job, load = setup
    job_id = new_job()
    with session_factory() as db:
        job = db.get(SyncJob, job_id)
        job.status, job.started_at = "running", utcnow() - timedelta(hours=1)
        db.commit()
    new_id = new_job()
    assert load(job_id).status == "failed" and load(job_id).error_code == "interrupted"
    assert load(new_id).status == "queued"


def test_job_is_claimed_only_once(setup, provider):  # type: ignore[no-untyped-def]
    _, run, new_job, load = setup
    provider.activities = [make_activity("1")]
    job_id = new_job()
    run(job_id)
    run(job_id)  # redelivery of a finished job
    assert load(job_id).status == "succeeded"
    assert provider.calls.count("open_session") == 1


def test_redelivery_fails_dead_running_job_but_not_a_live_one(setup, session_factory):  # type: ignore[no-untyped-def]
    _, run, new_job, load = setup
    job_id = new_job()
    with session_factory() as db:
        job = db.get(SyncJob, job_id)
        job.status, job.started_at = "running", utcnow() - timedelta(minutes=1)
        db.commit()
    run(job_id)
    assert load(job_id).status == "running"
    with session_factory() as db:
        db.get(SyncJob, job_id).started_at = utcnow() - timedelta(hours=1)
        db.commit()
    run(job_id)
    assert load(job_id).status == "failed" and load(job_id).error_code == "interrupted"


def test_soft_time_limit_fails_job_with_safe_message(setup, provider):  # type: ignore[no-untyped-def]
    _, run, new_job, load = setup
    session = provider.open_session("x")

    def boom(*_a, **_k):  # type: ignore[no-untyped-def]
        raise SoftTimeLimitExceeded("secret detail")

    session.sync_activities = boom
    provider.open_session = lambda _tokens: session
    job_id = new_job()
    run(job_id)
    job = load(job_id)
    assert job.status == "failed" and job.error_code == "interrupted"
    assert "secret" not in (job.message or "")


def _hook_sync(provider, action):  # type: ignore[no-untyped-def]
    session = provider.open_session("x")
    original = session.sync_activities

    def hooked(since, until):  # type: ignore[no-untyped-def]
        action()
        return original(since, until)

    session.sync_activities = hooked
    provider.open_session = lambda _tokens: session


def test_job_deleted_during_run_does_not_crash(setup, provider, session_factory):  # type: ignore[no-untyped-def]
    _, run, new_job, _ = setup
    provider.activities = [make_activity("1")]
    job_id = new_job()

    def delete_job() -> None:
        with session_factory() as other:
            other.execute(delete(SyncJob))
            other.commit()

    _hook_sync(provider, delete_job)
    run(job_id)  # must not raise
    with session_factory() as db:
        assert db.query(SyncJob).count() == 0


def test_disconnect_during_run_does_not_crash(setup, provider, session_factory):  # type: ignore[no-untyped-def]
    _, run, new_job, load = setup
    provider.activities = [make_activity("1")]
    job_id = new_job()

    def disconnect() -> None:
        with session_factory() as other:
            other.execute(delete(ProviderConnection))
            other.commit()

    _hook_sync(provider, disconnect)
    run(job_id)
    assert load(job_id).status == "succeeded"
    with session_factory() as db:
        assert db.query(ProviderConnection).count() == 0

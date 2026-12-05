import logging
import uuid
from dataclasses import replace
from datetime import UTC, datetime

import pytest
from sqlalchemy import text

from app.db.models import ProviderConnection
from tests.fakes import make_activity

PW = "my-garmin-password-123"


def connect(client, email="runner@example.com"):  # type: ignore[no-untyped-def]
    return client.post("/garmin/connect", json={"email": email, "password": PW})


def dump_db(session_factory) -> str:  # type: ignore[no-untyped-def]
    """Alle Tabelleninhalte als Text, um Klartext-Geheimnisse auszuschließen."""
    out = []
    with session_factory() as db:
        for (name,) in db.execute(text("select name from sqlite_master where type='table'")):
            for row in db.execute(text(f"select * from {name}")):  # noqa: S608
                out.append(repr(row))
    return "\n".join(out)


def test_connect_stores_only_encrypted_tokens_and_no_password(client, provider, session_factory):
    client.register("u@example.com")
    r = connect(client)
    assert r.status_code == 200 and r.json()["status"] == "connected"
    assert provider.seen_passwords == [PW]  # nur der Provider sieht das Passwort
    dump = dump_db(session_factory)
    assert PW not in dump
    assert "garmin-token-secret" not in dump
    with session_factory() as db:
        conn = db.query(ProviderConnection).one()
        assert conn.encrypted_tokens and conn.encrypted_tokens[:1] == b"\x01"


def test_password_never_logged_or_echoed(client, caplog):
    client.register("log@example.com")
    caplog.set_level(logging.DEBUG)
    r = client.post("/garmin/connect", json={"email": "bad@garmin.test", "password": PW})
    assert r.status_code == 400 and PW not in r.text
    r = client.post("/garmin/connect", json={"email": "x@garmin.test"})  # Validierungsfehler
    assert r.status_code == 422
    r = client.post("/garmin/connect", json={"email": "x@garmin.test", "password": ""})
    assert r.status_code == 422 and "input" not in r.text
    assert PW not in caplog.text


def test_failure_messages_are_translated(client):
    client.register("err@example.com")
    r = connect(client, "bad@garmin.test")
    assert r.status_code == 400 and r.json()["code"] == "auth_failed"
    assert "Zugangsdaten" in r.json()["detail"]
    r = connect(client, "blocked@garmin.test")
    assert r.status_code == 502 and "FIT" in r.json()["detail"]


def test_mfa_flow(client, session_factory):
    client.register("mfa-user@example.com")
    r = connect(client, "mfa@garmin.test")
    assert r.json()["status"] == "mfa_pending"
    assert "mfa-state-secret" not in dump_db(session_factory)
    bad = client.post("/garmin/mfa", json={"code": "000000"})
    assert bad.status_code == 400 and bad.json()["code"] == "mfa_invalid"
    assert client.get("/garmin/status").json()["status"] == "mfa_pending"
    ok = client.post("/garmin/mfa", json={"code": "123456"})
    assert ok.json()["status"] == "connected"
    dump = dump_db(session_factory)
    assert "garmin-token-secret" not in dump and "123456" not in dump
    with session_factory() as db:
        assert db.query(ProviderConnection).one().encrypted_mfa_state is None


def test_mfa_without_pending_login_or_expired(client, session_factory):
    from datetime import timedelta

    from app.db.base import utcnow

    client.register("nomfa@example.com")
    assert client.post("/garmin/mfa", json={"code": "123456"}).json()["code"] == "mfa_expired"
    connect(client, "mfa@garmin.test")
    with session_factory() as db:
        conn = db.query(ProviderConnection).one()
        conn.mfa_expires_at = utcnow() - timedelta(minutes=1)
        db.commit()
    assert client.get("/garmin/status").json()["status"] == "disconnected"
    assert client.post("/garmin/mfa", json={"code": "123456"}).json()["code"] == "mfa_expired"


def test_sync_imports_activities_and_computes_best_efforts(client, provider):
    client.register("sync@example.com")
    connect(client)
    provider.activities = [
        make_activity("1001", days_ago=5, speed=4.0, total_m=6000),
        make_activity("1002", days_ago=20, speed=5.0, total_m=3000),
        make_activity("1003", days_ago=30, speed=9.0, total_m=20000, activity_type="cycling"),
    ]
    r = client.post("/garmin/sync")
    assert r.status_code == 202
    job = client.get(f"/jobs/{r.json()['id']}").json()
    assert job["status"] == "succeeded"
    assert (job["activities_found"], job["activities_imported"]) == (2, 2)
    assert "fetch:1003" not in provider.calls  # Radfahren wird nicht geladen
    best = {e["distance_m"]: e["effort"] for e in client.get("/best-efforts").json()["results"]}
    assert best[1000]["duration_s"] == pytest.approx(200)  # schnellere Aktivität gewinnt
    assert best[1000]["activity"]["id"]
    assert best[5000]["duration_s"] == pytest.approx(1250)
    assert best[10000] is None
    assert client.get("/garmin/status").json()["last_synced_at"]


def test_sync_is_idempotent_no_duplicates(client, provider):
    client.register("idem@example.com")
    connect(client)
    provider.activities = [make_activity("2001")]
    client.post("/garmin/sync")
    provider.calls.clear()
    job = client.get(f"/jobs/{client.post('/garmin/sync').json()['id']}").json()
    assert job["activities_imported"] == 0 and job["activities_skipped"] == 1
    assert not any(c.startswith("fetch") for c in provider.calls)
    assert client.get("/activities").json()["total"] == 1


def test_sync_requires_connection(client):
    client.register("noconn@example.com")
    assert client.post("/garmin/sync").status_code == 409


def test_rate_limit_from_garmin_fails_job_without_retry(client, provider, sleeps):
    client.register("rl@example.com")
    connect(client)
    provider.activities = [make_activity("3001")]
    provider.fetch_failures = ["rate_limited"]
    job = client.get(f"/jobs/{client.post('/garmin/sync').json()['id']}").json()
    assert job["status"] == "failed" and job["error_code"] == "rate_limited"
    assert "später" in job["message"]
    assert provider.calls.count("fetch:3001") == 1 and sleeps == []


def test_transient_errors_are_retried_with_exponential_backoff(client, provider, sleeps):
    client.register("retry@example.com")
    connect(client)
    provider.activities = [make_activity("4001")]
    provider.fetch_failures = ["unavailable", "unavailable"]
    job = client.get(f"/jobs/{client.post('/garmin/sync').json()['id']}").json()
    assert job["status"] == "succeeded"
    assert len(sleeps) == 2 and sleeps[1] > sleeps[0] * 1.5  # 0.5 s, dann ~1 s (+Jitter)


def test_persistent_outage_fails_after_max_attempts(client, provider, sleeps):
    client.register("down@example.com")
    connect(client)
    provider.list_error = "unavailable"
    job = client.get(f"/jobs/{client.post('/garmin/sync').json()['id']}").json()
    assert job["status"] == "failed" and job["error_code"] == "unavailable"
    assert provider.calls.count("sync_activities") == 3 and len(sleeps) == 2


def test_expired_garmin_session_marks_connection(client, provider):
    client.register("exp@example.com")
    connect(client)
    provider.list_error = "session_expired"
    job = client.get(f"/jobs/{client.post('/garmin/sync').json()['id']}").json()
    assert job["error_code"] == "session_expired"
    st = client.get("/garmin/status").json()
    assert st["status"] == "error" and "erneut verbinden" in st["message"]


def test_tokens_refreshed_by_library_are_stored_encrypted(client, provider, session_factory):
    client.register("refresh@example.com")
    connect(client)
    provider.activities = [make_activity("5001")]
    client.post("/garmin/sync")
    assert "refreshed" not in dump_db(session_factory)


def test_disconnect_deletes_tokens(client, provider, session_factory):
    client.register("disc@example.com")
    connect(client)
    assert client.delete("/garmin").status_code == 204
    with session_factory() as db:
        assert db.query(ProviderConnection).count() == 0
    assert client.get("/garmin/status").json()["status"] == "disconnected"
    assert provider.disconnected_with == ["garmin-token-secret-runner@example.com"]
    assert client.post("/garmin/sync").status_code == 409


def test_delete_imported_data_and_account(client, provider, session_factory):
    client.register("del@example.com")
    connect(client)
    provider.activities = [make_activity("6001")]
    client.post("/garmin/sync")
    assert client.delete("/account/data").status_code == 204
    assert client.get("/activities").json()["total"] == 0
    assert client.get("/jobs").json() == []
    assert client.get("/garmin/status").json()["status"] == "connected"
    assert (
        client.request("DELETE", "/account", json={"password": "wrong-password"}).status_code == 403
    )
    assert (
        client.request("DELETE", "/account", json={"password": "correct horse battery"}).status_code
        == 204
    )
    assert client.get("/auth/session").status_code == 401
    with session_factory() as db:
        assert db.query(ProviderConnection).count() == 0


def test_only_one_sync_job_at_a_time(client, provider, session_factory):
    from app.services import jobs

    client.register("one@example.com")
    connect(client)
    user_id = client.get("/auth/session").json()["user"]["id"]
    with session_factory() as db:
        jobs.create_job(db, uuid.UUID(user_id), "garmin_sync")
    assert client.post("/garmin/sync").status_code == 409


def test_period_selection(client, provider):
    client.register("period@example.com")
    connect(client)
    last_year = datetime.now(UTC).year - 1
    old_summary, old_points = make_activity("7001", speed=5.0, total_m=2000)
    old = (replace(old_summary, start_time=datetime(last_year, 6, 1, 8, tzinfo=UTC)), old_points)
    provider.activities = [old, make_activity("7002", days_ago=3, speed=4.0, total_m=2000)]
    client.post("/garmin/sync")

    current = client.get("/best-efforts").json()
    assert current["period"]["key"] == "last_365_days"
    assert "Letzte 365 Tage" in current["period"]["label"]
    assert current["time_definition"]
    # Beide liegen in den letzten 365 Tagen (Juni des Vorjahres kann je nach Datum auch außerhalb liegen)
    assert current["results"][0]["effort"]["duration_s"] in (pytest.approx(250), pytest.approx(200))

    previous = client.get("/best-efforts?period=last_calendar_year").json()
    assert str(last_year) in previous["period"]["label"]
    assert previous["results"][0]["effort"]["duration_s"] == pytest.approx(200)
    assert previous["results"][0]["effort"]["activity"]["id"]
    assert client.get("/best-efforts?period=bogus").status_code == 422

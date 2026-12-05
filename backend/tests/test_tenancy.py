import uuid

import pytest

from app.db.models import Activity, ProviderConnection
from app.providers.base import ProviderError
from app.security.crypto import TokenCipher
from app.services import connections
from tests.fakes import make_activity
from tests.fit_builder import steady_fit
from tests.test_fit import recent, upload


@pytest.fixture
def two_users(make_client, provider):
    alice, bob = make_client("alice@example.com"), make_client("bob@example.com")
    alice.post("/garmin/connect", json={"email": "alice@garmin.test", "password": "pw"})
    provider.activities = [make_activity("A1", speed=4.0)]
    job = alice.post("/garmin/sync").json()
    upload(alice, steady_fit(recent(), 5.0, 3000))
    return alice, bob, job


@pytest.mark.parametrize(
    ("method", "url"),
    [
        ("GET", "/auth/session"),
        ("GET", "/garmin/status"),
        ("POST", "/garmin/connect"),
        ("POST", "/garmin/mfa"),
        ("POST", "/garmin/sync"),
        ("DELETE", "/garmin"),
        ("POST", "/imports/fit"),
        ("GET", "/jobs"),
        ("GET", f"/jobs/{uuid.uuid4()}"),
        ("GET", "/activities"),
        ("GET", f"/activities/{uuid.uuid4()}"),
        ("GET", "/best-efforts"),
        ("DELETE", "/account/data"),
        ("DELETE", "/account"),
    ],
)
def test_all_endpoints_require_authentication(client, method, url):
    assert client.request(method, url).status_code == 401


def test_user_cannot_read_foreign_jobs_or_activities(two_users):
    alice, bob, job = two_users
    assert alice.get(f"/jobs/{job['id']}").status_code == 200
    assert bob.get(f"/jobs/{job['id']}").status_code == 404
    assert bob.get("/jobs").json() == []
    aid = alice.get("/activities").json()["items"][0]["id"]
    assert alice.get(f"/activities/{aid}").status_code == 200
    assert bob.get(f"/activities/{aid}").status_code == 404
    assert bob.get("/activities").json() == {"total": 0, "items": []}


def test_best_efforts_are_per_user(two_users):
    alice, bob, _ = two_users
    assert alice.get("/best-efforts").json()["results"][0]["effort"] is not None
    assert all(r["effort"] is None for r in bob.get("/best-efforts").json()["results"])


def test_garmin_connection_is_per_user(two_users, session_factory, provider):
    alice, bob, _ = two_users
    assert alice.get("/garmin/status").json()["status"] == "connected"
    assert bob.get("/garmin/status").json()["status"] == "disconnected"
    assert bob.post("/garmin/sync").status_code == 409  # nutzt nicht Alices Verbindung
    bob.delete("/garmin")
    assert alice.get("/garmin/status").json()["status"] == "connected"
    assert provider.disconnected_with == []


def test_deleting_data_or_account_only_affects_own_records(two_users, session_factory):
    alice, bob, _ = two_users
    bob.delete("/account/data")
    assert alice.get("/activities").json()["total"] == 2
    assert (
        bob.request("DELETE", "/account", json={"password": "correct horse battery"}).status_code
        == 204
    )
    assert alice.get("/activities").json()["total"] == 2
    with session_factory() as db:
        assert db.query(ProviderConnection).count() == 1


def test_sync_job_only_touches_owner_data(two_users, session_factory, provider):
    alice, bob, _ = two_users
    with session_factory() as db:
        assert {a.user_id for a in db.query(Activity)} == {
            uuid.UUID(alice.get("/auth/session").json()["user"]["id"])
        }


def test_same_external_id_may_exist_for_different_users_but_not_twice_per_user(
    make_client, provider
):
    a, b = make_client("a1@example.com"), make_client("b1@example.com")
    for c in (a, b):
        c.post("/garmin/connect", json={"email": "x@garmin.test", "password": "pw"})
    provider.activities = [make_activity("SAME")]
    a.post("/garmin/sync")
    b.post("/garmin/sync")
    assert a.get("/activities").json()["total"] == 1
    assert b.get("/activities").json()["total"] == 1


def test_tokens_cannot_be_decrypted_for_another_user(two_users, session_factory, settings):
    alice, bob, _ = two_users
    cipher = TokenCipher(settings.token_encryption_keys)
    with session_factory() as db:
        conn = db.query(ProviderConnection).one()
        conn.user_id = uuid.UUID(bob.get("/auth/session").json()["user"]["id"])  # manipuliert
        with pytest.raises(ProviderError):
            connections.load_tokens(conn, cipher)
        db.rollback()


def test_mfa_state_of_other_user_is_not_usable(make_client):
    alice, bob = make_client("a2@example.com"), make_client("b2@example.com")
    alice.post("/garmin/connect", json={"email": "mfa@garmin.test", "password": "pw"})
    assert bob.post("/garmin/mfa", json={"code": "123456"}).json()["code"] == "mfa_expired"
    assert alice.get("/garmin/status").json()["status"] == "mfa_pending"


def test_sessions_are_not_interchangeable(two_users):
    alice, bob, _ = two_users
    # Alices CSRF-Token mit Bobs Cookie funktioniert nicht.
    r = bob.http.post("/api/v1/garmin/sync", headers={"X-CSRF-Token": alice.csrf})
    assert r.status_code == 403

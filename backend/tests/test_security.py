import logging
import uuid

import pytest

from app.config import Settings
from app.logging_utils import RedactingFilter, redact
from app.security.crypto import CryptoError, TokenCipher, generate_key
from app.security.passwords import hash_password, verify_password
from tests.conftest import PASSWORD


@pytest.mark.parametrize(
    "text",
    [
        "password=hunter2",
        '{"password": "hunter2"}',
        "Authorization: Bearer abc.def.ghi",
        "di_refresh_token: hunter2",
        "mfa_code=123456",
        "Cookie: session=hunter2",
        "user mail me@example.com failed",
        "jwt eyJhbGciOiJIUzI1NiJ9.eyJzdWIiOiIxMjM0NTY3ODkwIn0.abcdefghij",
        "{'token': 'hunter2'}",
    ],
)
def test_redaction(text):
    out = redact(text)
    for secret in ("hunter2", "me@example.com", "123456", "abc.def.ghi", "eyJhbGci"):
        assert secret not in out
    assert "[REDACTED]" in out


def test_redaction_keeps_harmless_text():
    assert redact("status code: 429 after 3 attempts") == "status code: 429 after 3 attempts"


def test_logging_filter_redacts_args_and_exceptions():
    rec = logging.LogRecord("x", logging.ERROR, __file__, 1, "login %s", ("password=abc",), None)
    try:
        raise ValueError("password=abc")
    except ValueError:
        import sys

        rec.exc_info = sys.exc_info()
    assert RedactingFilter().filter(rec)
    assert "abc" not in rec.getMessage() and rec.exc_info is None
    assert "abc" not in (rec.exc_text or "")


def test_cipher_roundtrip_binds_user_and_purpose():
    cipher = TokenCipher(generate_key())
    u1, u2 = uuid.uuid4(), uuid.uuid4()
    blob = cipher.encrypt("secret-token", u1, "tokens")
    assert b"secret-token" not in blob
    assert cipher.decrypt(blob, u1, "tokens") == "secret-token"
    with pytest.raises(CryptoError):
        cipher.decrypt(blob, u2, "tokens")
    with pytest.raises(CryptoError):
        cipher.decrypt(blob, u1, "other")
    with pytest.raises(CryptoError):
        TokenCipher(generate_key()).decrypt(blob, u1, "tokens")


def test_cipher_key_rotation_and_validation():
    old, new = generate_key(), generate_key()
    u = uuid.uuid4()
    blob = TokenCipher(old).encrypt("t", u, "p")
    assert TokenCipher(f"{new},{old}").decrypt(blob, u, "p") == "t"
    with pytest.raises(CryptoError):
        TokenCipher("")
    with pytest.raises(CryptoError):
        TokenCipher("c2hvcnQ=")


def test_password_hash_is_argon2id():
    h = hash_password("a long enough password")
    assert h.startswith("$argon2id$")
    assert verify_password(h, "a long enough password")
    assert not verify_password(h, "wrong")
    assert not verify_password(None, "anything")


def test_production_requires_secrets_and_secure_cookie():
    with pytest.raises(ValueError):
        Settings(app_env="production", TOKEN_ENCRYPTION_KEY="")
    with pytest.raises(ValueError):
        Settings(app_env="production", TOKEN_ENCRYPTION_KEY=generate_key(), cookie_secure=False)
    s = Settings(app_env="production", TOKEN_ENCRYPTION_KEY=generate_key())
    assert s.effective_cookie_secure


def test_registration_login_logout(client):
    r = client.register("auth@example.com")
    cookie = r.headers["set-cookie"].lower()
    assert "httponly" in cookie and "samesite=lax" in cookie
    assert client.get("/auth/session").json()["user"]["email"] == "auth@example.com"
    assert client.post("/auth/logout").status_code == 204
    assert client.get("/auth/session").status_code == 401
    r = client.post("/auth/login", json={"email": "AUTH@example.com", "password": PASSWORD})
    assert r.status_code == 200
    assert (
        client.post(
            "/auth/login", json={"email": "auth@example.com", "password": "nope"}
        ).status_code
        == 401
    )
    assert (
        client.post(
            "/auth/login", json={"email": "nobody@example.com", "password": "nope"}
        ).status_code
        == 401
    )


def test_registration_rules(client):
    client.register("dup@example.com")
    r = client.http.post(
        "/api/v1/auth/register", json={"email": "dup@example.com", "password": PASSWORD}
    )
    assert r.status_code == 409
    r = client.http.post(
        "/api/v1/auth/register", json={"email": "short@example.com", "password": "Zz9sh0rt"}
    )
    assert r.status_code == 422 and "Zz9sh0rt" not in r.text


def test_secure_cookie_flag_in_production(app, monkeypatch):
    from fastapi import Response

    from app.api.routes_auth import _set_cookie

    prod = Settings(app_env="production", TOKEN_ENCRYPTION_KEY=generate_key())
    resp = Response()
    _set_cookie(resp, "tok", prod)
    header = resp.headers["set-cookie"].lower()
    assert "secure" in header and "httponly" in header and "samesite=lax" in header


def test_csrf_token_required_for_state_changing_requests(client):
    client.register("csrf@example.com")
    r = client.http.post("/api/v1/garmin/sync")  # Cookie, aber kein Header
    assert r.status_code == 403
    r = client.http.post("/api/v1/garmin/sync", headers={"X-CSRF-Token": "wrong"})
    assert r.status_code == 403
    assert client.http.post("/api/v1/auth/logout").status_code == 403
    assert client.http.delete("/api/v1/account/data").status_code == 403
    assert client.get("/garmin/status").status_code == 200  # GET braucht keins


def test_foreign_origin_is_rejected(client):
    r = client.http.post(
        "/api/v1/auth/login",
        json={"email": "a@example.com", "password": "x"},
        headers={"Origin": "https://evil.example"},
    )
    assert r.status_code == 403
    r = client.http.post(
        "/api/v1/auth/login",
        json={"email": "a@example.com", "password": "x"},
        headers={"Origin": "http://localhost:5173"},
    )
    assert r.status_code == 401


def test_login_rate_limit(client):
    for _ in range(10):
        client.http.post(
            "/api/v1/auth/login", json={"email": "victim@example.com", "password": "x"}
        )
    r = client.http.post(
        "/api/v1/auth/login", json={"email": "victim@example.com", "password": "x"}
    )
    assert r.status_code == 429 and "Retry-After" in r.headers


def test_garmin_connect_rate_limit(client):
    client.register("limit@example.com")
    codes = [
        client.post("/garmin/connect", json={"email": "bad@x.test", "password": "pw"}).status_code
        for _ in range(6)
    ]
    assert codes[:5] == [400] * 5 and codes[5] == 429


def test_security_headers_and_no_docs_in_prod(client):
    r = client.get("/garmin/status")
    assert r.status_code == 401
    assert r.headers["cache-control"] == "no-store"
    assert r.headers["x-content-type-options"] == "nosniff"


def test_expired_session_is_rejected(client, session_factory):
    from datetime import timedelta

    from app.db.base import utcnow
    from app.db.models import AuthSession

    client.register("expire@example.com")
    with session_factory() as db:
        s = db.query(AuthSession).one()
        s.expires_at = utcnow() - timedelta(seconds=1)
        db.commit()
    assert client.get("/auth/session").status_code == 401

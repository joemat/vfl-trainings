import os

os.environ.update(
    APP_ENV="test",
    DATABASE_URL="sqlite://",
    TOKEN_ENCRYPTION_KEY="dGVzdC1rZXktdGVzdC1rZXktdGVzdC1rZXktMTIzNDU=",
    SYNC_REQUEST_DELAY_SECONDS="0",
    PROVIDER_RETRY_BASE_SECONDS="0.5",
)

import uuid  # noqa: E402
from collections.abc import Iterator  # noqa: E402

import pytest  # noqa: E402
from fastapi.testclient import TestClient  # noqa: E402
from sqlalchemy.orm import Session, sessionmaker  # noqa: E402

from app.api import deps  # noqa: E402
from app.config import Settings, get_settings  # noqa: E402
from app.db.base import Base  # noqa: E402
from app.db.session import get_db, make_engine  # noqa: E402
from app.main import create_app  # noqa: E402
from app.security.crypto import TokenCipher  # noqa: E402
from app.services.jobs import run_job  # noqa: E402
from app.worker.dispatch import CallbackDispatcher  # noqa: E402
from tests.fakes import FakeProvider  # noqa: E402

PASSWORD = "correct horse battery"


@pytest.fixture
def settings() -> Settings:
    return get_settings()


@pytest.fixture
def session_factory() -> Iterator[sessionmaker[Session]]:
    engine = make_engine("sqlite://")
    Base.metadata.create_all(engine)
    yield sessionmaker(engine, expire_on_commit=False)
    engine.dispose()


@pytest.fixture
def provider() -> FakeProvider:
    return FakeProvider()


@pytest.fixture
def sleeps() -> list[float]:
    return []


@pytest.fixture
def app(session_factory, provider, settings, sleeps):  # type: ignore[no-untyped-def]
    deps._limiter.cache_clear()
    application = create_app()

    def _db() -> Iterator[Session]:
        with session_factory() as s:
            yield s

    def _run(job_id: uuid.UUID) -> None:
        run_job(
            session_factory,
            job_id,
            provider=provider,
            cipher=TokenCipher(settings.token_encryption_keys),
            settings=settings,
            sleep=sleeps.append,
        )

    application.dependency_overrides[get_db] = _db
    application.dependency_overrides[deps.get_provider] = lambda: provider
    application.dependency_overrides[deps.get_dispatcher] = lambda: CallbackDispatcher(_run)
    return application


class Client:
    """TestClient-Hülle, die das CSRF-Token der Sitzung automatisch mitsendet."""

    def __init__(self, app) -> None:  # type: ignore[no-untyped-def]
        self.http = TestClient(app)
        self.csrf: str | None = None

    def register(self, email: str, password: str = PASSWORD):  # type: ignore[no-untyped-def]
        r = self.http.post("/api/v1/auth/register", json={"email": email, "password": password})
        assert r.status_code == 201, r.text
        self.csrf = r.json()["csrf_token"]
        return r

    def request(self, method: str, url: str, **kw):  # type: ignore[no-untyped-def]
        headers = kw.pop("headers", {})
        if self.csrf and "X-CSRF-Token" not in headers:
            headers["X-CSRF-Token"] = self.csrf
        return self.http.request(method, "/api/v1" + url, headers=headers, **kw)

    def get(self, url, **kw):  # type: ignore[no-untyped-def]
        return self.request("GET", url, **kw)

    def post(self, url, **kw):  # type: ignore[no-untyped-def]
        return self.request("POST", url, **kw)

    def delete(self, url, **kw):  # type: ignore[no-untyped-def]
        return self.request("DELETE", url, **kw)


@pytest.fixture
def client(app) -> Client:  # type: ignore[no-untyped-def]
    return Client(app)


@pytest.fixture
def make_client(app):  # type: ignore[no-untyped-def]
    def _make(email: str) -> Client:
        c = Client(app)
        c.register(email)
        return c

    return _make

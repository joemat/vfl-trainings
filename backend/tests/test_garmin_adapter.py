"""Adapter-Tests gegen eine gefakte `garminconnect.Garmin`-Klasse (kein Netzwerk)."""

import io
import json
import zipfile

import garminconnect
import pytest
from garminconnect import (
    GarminConnectAuthenticationError,
    GarminConnectConnectionError,
    GarminConnectTooManyRequestsError,
)

from app.providers.base import ProviderError
from app.providers.garmin_connect import GarminConnectProvider
from tests.fit_builder import steady_fit
from tests.test_fit import recent


class FakeClient:
    def dumps(self) -> str:
        return '{"di_token": "t"}'


class FakeGarmin:
    ActivityDownloadFormat = garminconnect.Garmin.ActivityDownloadFormat
    login_result: tuple = (None, None)
    login_error: Exception | None = None
    activities: list = []
    archive: bytes = b""

    def __init__(self, email=None, password=None, return_on_mfa=False, **_):
        self.client = FakeClient()
        self.tokenstore = None

    def login(self, tokenstore=None):
        if self.login_error:
            raise self.login_error
        self.tokenstore = tokenstore
        return self.login_result

    def resume_login(self, state, code):
        if self.login_error:
            raise self.login_error
        assert state == {"flow": "x"}

    def get_activities_by_date(self, start, end):
        return self.activities

    def download_activity(self, activity_id, dl_fmt):
        assert dl_fmt == garminconnect.Garmin.ActivityDownloadFormat.ORIGINAL
        return self.archive


@pytest.fixture(autouse=True)
def fake(monkeypatch):
    monkeypatch.setattr(garminconnect, "Garmin", FakeGarmin)
    FakeGarmin.login_result, FakeGarmin.login_error = (None, None), None
    return FakeGarmin


def test_connect_returns_tokens_or_mfa_state(fake):
    p = GarminConnectProvider()
    assert p.connect("a@b.c", "pw").tokens == '{"di_token": "t"}'
    fake.login_result = ("needs_mfa", {"flow": "x"})
    r = p.connect("a@b.c", "pw")
    assert r.status == "mfa_required" and json.loads(r.mfa_state) == {"flow": "x"}
    assert p.complete_mfa(r.mfa_state, "123456").status == "connected"


@pytest.mark.parametrize(
    ("exc", "code"),
    [
        (GarminConnectAuthenticationError("password=secret"), "auth_failed"),
        (GarminConnectTooManyRequestsError("429 token=abc"), "rate_limited"),
        (GarminConnectConnectionError("Cloudflare CAPTCHA"), "unavailable"),
        (RuntimeError("boom password=secret"), "unavailable"),
    ],
)
def test_errors_are_translated_without_leaking_text(fake, exc, code):
    fake.login_error = exc
    with pytest.raises(ProviderError) as ei:
        GarminConnectProvider().connect("a@b.c", "secret")
    assert ei.value.code == code
    assert "secret" not in ei.value.message and "abc" not in ei.value.message
    assert ei.value.__cause__ is None


def test_wrong_mfa_code_maps_to_mfa_invalid(fake):
    fake.login_error = GarminConnectAuthenticationError("bad code")
    with pytest.raises(ProviderError) as ei:
        GarminConnectProvider().complete_mfa('{"flow": "x"}', "000000")
    assert ei.value.code == "mfa_invalid"


def test_expired_stored_session_maps_to_session_expired(fake):
    fake.login_error = GarminConnectAuthenticationError("401")
    with pytest.raises(ProviderError) as ei:
        GarminConnectProvider().open_session("{}")
    assert ei.value.code == "session_expired"


def test_sync_and_download_map_library_data(fake):
    fake.activities = [
        {
            "activityId": 99,
            "startTimeGMT": "2026-01-02 08:00:00",
            "duration": 1800.5,
            "distance": 5000.0,
            "activityType": {"typeKey": "running"},
        },
        {"activityId": None},
        "garbage",
    ]
    buf = io.BytesIO()
    with zipfile.ZipFile(buf, "w") as zf:
        zf.writestr("99_ACTIVITY.fit", steady_fit(recent(), 4.0, 1000))
    fake.archive = buf.getvalue()
    session = GarminConnectProvider().open_session("{}")
    (summary,) = session.sync_activities(recent().date(), recent().date())
    assert (summary.external_id, summary.activity_type, summary.distance_m) == (
        "99",
        "running",
        5000.0,
    )
    details = session.fetch_activity_details("99")
    assert details.summary.activity_type == "running" and len(details.points) == 251
    assert session.export_tokens() == '{"di_token": "t"}'


def test_zip_with_multiple_or_no_fit_is_rejected(fake):
    buf = io.BytesIO()
    with zipfile.ZipFile(buf, "w") as zf:
        zf.writestr("readme.txt", "x")
    fake.archive = buf.getvalue()
    with pytest.raises(ProviderError) as ei:
        GarminConnectProvider().open_session("{}").fetch_activity_details("1")
    assert ei.value.code == "invalid_file"

from datetime import UTC, datetime, timedelta

import pytest

from app.fit.parser import FitParseError, parse_fit
from tests.fit_builder import build_fit, steady_fit


def recent(days: float = 10) -> datetime:
    return (datetime.now(UTC) - timedelta(days=days)).replace(microsecond=0)


def upload(client, data: bytes, name: str = "run.fit"):  # type: ignore[no-untyped-def]
    return client.post("/imports/fit", files={"file": (name, data, "application/octet-stream")})


def test_parser_reads_session_and_records():
    start = recent()
    parsed = parse_fit(steady_fit(start, 4.0, 2000))
    assert parsed.activity_type == "running"
    assert parsed.start_time == start
    assert parsed.distance_m == pytest.approx(2000)
    assert parsed.duration_s == pytest.approx(500)
    assert len(parsed.points) == 501
    assert parsed.points[10].distance_m == pytest.approx(40)


def test_parser_rejects_garbage_and_corrupt_crc():
    with pytest.raises(FitParseError):
        parse_fit(b"x" * 100)
    data = bytearray(steady_fit(recent(), 4.0, 100))
    data[-1] ^= 0xFF
    with pytest.raises(FitParseError):
        parse_fit(bytes(data))


def test_parser_converts_semicircles():
    recs = [(i, None, (48.0 + i * 0.00003, 11.0)) for i in range(5)]
    parsed = parse_fit(build_fit(recent(), recs))
    assert parsed.points[2].lat == pytest.approx(48.00006, abs=1e-6)
    assert parsed.points[2].lon == pytest.approx(11.0, abs=1e-6)


def test_fit_import_runs_as_job_and_yields_best_efforts(client):
    client.register("fit@example.com")
    r = upload(client, steady_fit(recent(), 4.0, 6000))
    assert r.status_code == 202
    job = client.get(f"/jobs/{r.json()['id']}").json()
    assert job["status"] == "succeeded" and job["activities_imported"] == 1
    efforts = client.get("/best-efforts").json()["results"]
    by = {e["distance_m"]: e["effort"] for e in efforts}
    assert by[1000]["duration_s"] == pytest.approx(250)
    assert by[1000]["pace_s_per_km"] == pytest.approx(250)
    assert by[5000]["duration_s"] == pytest.approx(1250)
    assert by[10000] is None and by[20000] is None


def test_fit_import_duplicate_is_not_imported_twice(client):
    client.register("dup@example.com")
    data = steady_fit(recent(), 4.0, 3000)
    upload(client, data)
    job = client.get(f"/jobs/{upload(client, data).json()['id']}").json()
    assert job["status"] == "succeeded" and job["activities_skipped"] == 1
    assert client.get("/activities").json()["total"] == 1


def test_fit_same_activity_with_different_bytes_is_detected(client):
    client.register("dup2@example.com")
    start = recent()
    upload(client, steady_fit(start, 4.0, 3000))
    job = client.get(
        f"/jobs/{upload(client, steady_fit(start, 4.0, 3000, elapsed_s=751)).json()['id']}"
    ).json()
    assert job["activities_skipped"] == 1
    assert client.get("/activities").json()["total"] == 1


def test_fit_non_running_and_invalid_files_fail_with_clear_message(client):
    client.register("bad@example.com")
    r = upload(client, steady_fit(recent(), 8.0, 3000, sport=2))
    job = client.get(f"/jobs/{r.json()['id']}").json()
    assert job["status"] == "failed" and "running activity" in job["message"]
    assert upload(client, b"not a fit file at all").status_code == 422
    garbage = b"\x0e\x20\x00\x00\x10\x00\x00\x00.FIT\x00\x00" + b"\x00" * 20
    job = client.get(f"/jobs/{upload(client, garbage).json()['id']}").json()
    assert job["status"] == "failed" and job["error_code"] == "invalid_file"
    assert client.get("/activities").json()["total"] == 0


def test_fit_upload_size_limit(client, settings):
    client.register("big@example.com")
    big = steady_fit(recent(), 4.0, 100) + b"\0" * (settings.max_fit_upload_bytes + 1)
    assert upload(client, big).status_code == 413


def test_fit_payload_is_removed_after_processing(client, session_factory):
    from app.db.models import SyncJob

    client.register("payload@example.com")
    upload(client, steady_fit(recent(), 4.0, 1500))
    with session_factory() as db:
        assert all(j.payload is None for j in db.query(SyncJob))


def test_gps_only_fit_uses_haversine(client):
    client.register("gps@example.com")
    step = 4.0 / 111_195.0
    recs = [(i, None, (48.0 + i * step, 11.0)) for i in range(1300)]
    job = client.get(
        f"/jobs/{upload(client, build_fit(recent(), recs, total_distance_m=5196)).json()['id']}"
    ).json()
    assert job["status"] == "succeeded"
    one = client.get("/best-efforts").json()["results"][0]["effort"]
    assert one["duration_s"] == pytest.approx(250, rel=5e-3)

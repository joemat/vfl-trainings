"""Adapter für die inoffizielle Bibliothek `garminconnect` (getestet mit 0.3.x).

Belegte Bibliotheksfunktionen: Garmin(email, password, return_on_mfa=True).login(),
Garmin.resume_login(client_state, code), client.dumps()/loads() (Token-Serialisierung),
get_activities_by_date(start, end) und download_activity(id, ORIGINAL) (ZIP mit FIT).
Es werden weder CAPTCHA/MFA noch Rate Limits umgangen.
"""

import io
import json
import logging
import zipfile
from datetime import UTC, date, datetime
from typing import Any

from app.fit.parser import FitParseError, parse_fit
from app.providers.base import (
    ActivityDetails,
    ActivityProvider,
    ActivitySummary,
    ConnectResult,
    ProviderError,
    ProviderSession,
)

logger = logging.getLogger(__name__)
_MAX_FIT_BYTES = 15 * 1024 * 1024


def _map_error(exc: Exception, *, mfa: bool = False) -> ProviderError:
    from garminconnect import (
        GarminConnectAuthenticationError,
        GarminConnectConnectionError,
        GarminConnectTooManyRequestsError,
    )

    if isinstance(exc, ProviderError):
        return exc
    if isinstance(exc, GarminConnectTooManyRequestsError):
        return ProviderError("rate_limited")
    if isinstance(exc, GarminConnectAuthenticationError):
        return ProviderError("mfa_invalid" if mfa else "auth_failed")
    if isinstance(exc, GarminConnectConnectionError):
        return ProviderError("unavailable")
    # Nur den Typnamen loggen: Meldungstexte könnten Geheimnisse enthalten.
    logger.warning("Unerwarteter Garmin-Fehler: %s", type(exc).__name__)
    return ProviderError("unavailable")


def _parse_start(raw: Any) -> datetime | None:
    if not isinstance(raw, str):
        return None
    try:
        return datetime.strptime(raw[:19], "%Y-%m-%d %H:%M:%S").replace(tzinfo=UTC)
    except ValueError:
        return None


def _extract_fit(archive: bytes) -> bytes:
    try:
        with zipfile.ZipFile(io.BytesIO(archive)) as zf:
            members = [i for i in zf.infolist() if i.filename.lower().endswith(".fit")]
            if len(members) != 1 or members[0].file_size > _MAX_FIT_BYTES:
                raise ProviderError("invalid_file")
            with zf.open(members[0]) as fh:
                data = fh.read(_MAX_FIT_BYTES + 1)
    except zipfile.BadZipFile:
        # Manche Aktivitäten liefern direkt die FIT-Datei.
        data = archive
    if len(data) > _MAX_FIT_BYTES:
        raise ProviderError("invalid_file")
    return data


class _GarminSession:
    def __init__(self, api: Any):
        self._api = api

    def sync_activities(self, since: date, until: date) -> list[ActivitySummary]:
        try:
            raw = self._api.get_activities_by_date(since.isoformat(), until.isoformat())
        except Exception as exc:  # noqa: BLE001
            raise _map_error(exc) from None
        result: list[ActivitySummary] = []
        for item in raw or []:
            if not isinstance(item, dict):
                continue
            start = _parse_start(item.get("startTimeGMT"))
            activity_id = item.get("activityId")
            type_key = (item.get("activityType") or {}).get("typeKey")
            if start is None or activity_id is None or not isinstance(type_key, str):
                continue
            result.append(
                ActivitySummary(
                    external_id=str(activity_id),
                    activity_type=type_key,
                    start_time=start,
                    duration_s=float(item.get("duration") or 0.0),
                    distance_m=float(item.get("distance") or 0.0),
                )
            )
        return result

    def fetch_activity_details(self, external_id: str) -> ActivityDetails:
        from garminconnect import Garmin

        try:
            archive = self._api.download_activity(
                external_id, dl_fmt=Garmin.ActivityDownloadFormat.ORIGINAL
            )
            parsed = parse_fit(_extract_fit(bytes(archive)))
        except FitParseError:
            raise ProviderError("invalid_file") from None
        except Exception as exc:  # noqa: BLE001
            raise _map_error(exc) from None
        summary = ActivitySummary(
            external_id,
            parsed.activity_type,
            parsed.start_time,
            parsed.duration_s,
            parsed.distance_m,
        )
        return ActivityDetails(summary, parsed.points)

    def export_tokens(self) -> str:
        return str(self._api.client.dumps())


class GarminConnectProvider(ActivityProvider):
    name = "garmin"

    def connect(self, email: str, password: str) -> ConnectResult:
        from garminconnect import Garmin

        try:
            api = Garmin(email=email, password=password, return_on_mfa=True)
            status, state = api.login()
            if status == "needs_mfa":
                return ConnectResult("mfa_required", mfa_state=json.dumps(state))
            return ConnectResult("connected", tokens=str(api.client.dumps()))
        except Exception as exc:  # noqa: BLE001
            raise _map_error(exc) from None

    def complete_mfa(self, mfa_state: str, code: str) -> ConnectResult:
        from garminconnect import Garmin

        try:
            api = Garmin(return_on_mfa=True)
            api.resume_login(json.loads(mfa_state), code)
            return ConnectResult("connected", tokens=str(api.client.dumps()))
        except Exception as exc:  # noqa: BLE001
            raise _map_error(exc, mfa=True) from None

    def open_session(self, tokens: str) -> ProviderSession:
        from garminconnect import Garmin

        try:
            api = Garmin()
            api.login(tokenstore=tokens)  # JSON-String wird von der Bibliothek erkannt
        except Exception as exc:  # noqa: BLE001
            err = _map_error(exc)
            raise ProviderError(
                "session_expired" if err.code == "auth_failed" else err.code
            ) from None
        return _GarminSession(api)

    def disconnect(self, tokens: str | None) -> None:
        # Die Bibliothek bietet keinen belegten serverseitigen Widerruf; lokal werden die
        # Tokens vom Aufrufer gelöscht.
        return None

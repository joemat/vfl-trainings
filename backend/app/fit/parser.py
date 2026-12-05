"""Anbieterneutraler FIT-Parser (fitdecode). Liest Sitzung und Records einer Aktivitätsdatei."""

import io
import logging
from dataclasses import dataclass
from datetime import UTC, datetime
from struct import error as struct_error

import fitdecode

from app.analysis.best_efforts import TrackPoint

logger = logging.getLogger(__name__)
MAX_RECORDS = 200_000
_SEMICIRCLE_TO_DEG = 180.0 / 2**31
_SPORT_RUNNING = "running"


class FitParseError(Exception):
    """Datei ist keine auswertbare FIT-Aktivität. Meldung ist nutzerfreundlich und unkritisch."""


@dataclass(slots=True)
class ParsedFit:
    activity_type: str
    start_time: datetime
    duration_s: float
    distance_m: float
    points: list[TrackPoint]


def _as_utc(value: object) -> datetime | None:
    if not isinstance(value, datetime):
        return None
    return value.replace(tzinfo=UTC) if value.tzinfo is None else value.astimezone(UTC)


def _num(frame: "fitdecode.FitDataMessage", name: str) -> float | None:
    if not frame.has_field(name):
        return None
    value = frame.get_value(name, fallback=None)
    return float(value) if isinstance(value, int | float) and not isinstance(value, bool) else None


def _activity_type(sport: object, sub_sport: object) -> str:
    if sport == _SPORT_RUNNING:
        return {
            "trail": "trail_running",
            "treadmill": "treadmill_running",
            "track": "track_running",
            "virtual_activity": "virtual_run",
        }.get(str(sub_sport), "running")
    return str(sport) if sport else "unknown"


def parse_fit(data: bytes) -> ParsedFit:
    points: list[TrackPoint] = []
    session: dict[str, object] = {}
    first_ts: datetime | None = None
    last_ts: datetime | None = None
    last_distance: float | None = None
    try:
        with fitdecode.FitReader(
            io.BytesIO(data),
            check_crc=fitdecode.CrcCheck.RAISE,
            error_handling=fitdecode.ErrorHandling.RAISE,
        ) as r:
            for frame in r:
                if not isinstance(frame, fitdecode.FitDataMessage):
                    continue
                if frame.name == "record":
                    if len(points) >= MAX_RECORDS:
                        raise FitParseError("Die FIT-Datei enthält zu viele Datenpunkte.")
                    ts = _as_utc(frame.get_value("timestamp", fallback=None))
                    if ts is None:
                        continue
                    first_ts = first_ts or ts
                    last_ts = ts
                    lat, lon = _num(frame, "position_lat"), _num(frame, "position_long")
                    dist = _num(frame, "distance")
                    last_distance = dist if dist is not None else last_distance
                    points.append(
                        TrackPoint(
                            ts.timestamp(),
                            dist,
                            lat * _SEMICIRCLE_TO_DEG if lat is not None else None,
                            lon * _SEMICIRCLE_TO_DEG if lon is not None else None,
                        )
                    )
                elif frame.name == "session" and not session:
                    session = {
                        "sport": frame.get_value("sport", fallback=None),
                        "sub_sport": frame.get_value("sub_sport", fallback=None),
                        "start_time": _as_utc(frame.get_value("start_time", fallback=None)),
                        "elapsed": _num(frame, "total_elapsed_time"),
                        "distance": _num(frame, "total_distance"),
                    }
    except FitParseError:
        raise
    except (fitdecode.FitError, ValueError, KeyError, OverflowError, struct_error) as exc:
        logger.info("FIT-Datei nicht lesbar: %s", type(exc).__name__)
        raise FitParseError("Die Datei ist keine gültige FIT-Datei.") from exc

    start = session.get("start_time") or first_ts
    if not isinstance(start, datetime):
        raise FitParseError("Die FIT-Datei enthält keine Aktivität mit Startzeit.")
    elapsed = session.get("elapsed")
    if not isinstance(elapsed, float):
        elapsed = (last_ts - first_ts).total_seconds() if first_ts and last_ts else 0.0
    distance = session.get("distance")
    if not isinstance(distance, float):
        distance = last_distance or 0.0
    return ParsedFit(
        activity_type=_activity_type(session.get("sport"), session.get("sub_sport")),
        start_time=start,
        duration_s=elapsed,
        distance_m=distance,
        points=points,
    )

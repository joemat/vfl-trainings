from dataclasses import dataclass
from datetime import UTC, datetime, timedelta

PERIOD_LAST_365 = "last_365_days"
PERIOD_LAST_YEAR = "last_calendar_year"
PERIOD_KEYS = (PERIOD_LAST_365, PERIOD_LAST_YEAR)


@dataclass(frozen=True, slots=True)
class Period:
    key: str
    start: datetime  # inklusive
    end: datetime  # exklusive
    label: str


def resolve_period(key: str, now: datetime | None = None) -> Period:
    """Periods in UTC. 'last_calendar_year' = previous calendar year (1 Jan to 31 Dec, UTC)."""
    now = (now or datetime.now(UTC)).astimezone(UTC)
    if key == PERIOD_LAST_365:
        start = now - timedelta(days=365)
        return Period(
            key,
            start,
            now + timedelta(seconds=1),
            f"Letzte 365 Tage ({start:%d.%m.%Y} – {now:%d.%m.%Y})",
        )
    if key == PERIOD_LAST_YEAR:
        year = now.year - 1
        return Period(
            key,
            datetime(year, 1, 1, tzinfo=UTC),
            datetime(year + 1, 1, 1, tzinfo=UTC),
            f"Kalenderjahr {year} (01.01.{year} – 31.12.{year})",
        )
    raise ValueError(f"Unknown period: {key}")


def sync_window(now: datetime | None = None) -> tuple[datetime, datetime]:
    """Fetch period of the sync: covers both analysis periods."""
    now = (now or datetime.now(UTC)).astimezone(UTC)
    return datetime(now.year - 1, 1, 1, tzinfo=UTC), now

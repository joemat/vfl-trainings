from datetime import UTC, date, datetime, timedelta

from app.analysis.best_efforts import TrackPoint
from app.providers.base import (
    ActivityDetails,
    ActivitySummary,
    ConnectResult,
    ProviderError,
)


def steady_points(speed: float, total_m: float, step_s: float = 1.0) -> list[TrackPoint]:
    n = int(total_m / (speed * step_s))
    return [TrackPoint(1_700_000_000 + i * step_s, i * speed * step_s) for i in range(n + 1)]


def make_activity(
    ext_id: str,
    days_ago: float = 10,
    speed: float = 4.0,
    total_m: float = 6000,
    activity_type: str = "running",
) -> tuple[ActivitySummary, list[TrackPoint]]:
    start = datetime.now(UTC) - timedelta(days=days_ago)
    summary = ActivitySummary(ext_id, activity_type, start, total_m / speed, total_m)
    return summary, steady_points(speed, total_m)


class FakeSession:
    def __init__(self, provider: "FakeProvider", tokens: str):
        self.p = provider
        self.tokens = tokens

    def sync_activities(self, since: date, until: date) -> list[ActivitySummary]:
        self.p.calls.append("sync_activities")
        if self.p.list_error:
            raise ProviderError(self.p.list_error)
        return [s for s, _ in self.p.activities]

    def fetch_activity_details(self, external_id: str) -> ActivityDetails:
        self.p.calls.append(f"fetch:{external_id}")
        if self.p.fetch_failures:
            raise ProviderError(self.p.fetch_failures.pop(0))
        for summary, points in self.p.activities:
            if summary.external_id == external_id:
                return ActivityDetails(summary, points)
        raise ProviderError("invalid_file")

    def export_tokens(self) -> str:
        return self.tokens + "-refreshed"


class FakeProvider:
    """Mock-Provider ohne Netzwerk. Verhalten wird über die E-Mail-Adresse gesteuert."""

    name = "garmin"

    def __init__(self) -> None:
        self.activities: list[tuple[ActivitySummary, list[TrackPoint]]] = []
        self.calls: list[str] = []
        self.seen_passwords: list[str] = []
        self.disconnected_with: list[str | None] = []
        self.list_error: str | None = None
        self.fetch_failures: list[str] = []

    def connect(self, email: str, password: str) -> ConnectResult:
        self.seen_passwords.append(password)
        if email.startswith("bad"):
            raise ProviderError("auth_failed")
        if email.startswith("blocked"):
            raise ProviderError("unavailable")
        if email.startswith("mfa"):
            return ConnectResult("mfa_required", mfa_state=f"mfa-state-secret-{email}")
        return ConnectResult("connected", tokens=f"garmin-token-secret-{email}")

    def complete_mfa(self, mfa_state: str, code: str) -> ConnectResult:
        if code != "123456":
            raise ProviderError("mfa_invalid")
        return ConnectResult("connected", tokens="garmin-token-secret-after-mfa")

    def open_session(self, tokens: str) -> FakeSession:
        self.calls.append("open_session")
        return FakeSession(self, tokens)

    def disconnect(self, tokens: str | None) -> None:
        self.disconnected_with.append(tokens)

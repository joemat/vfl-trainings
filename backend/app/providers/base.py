"""Provider interface. The rest of the application knows no library details."""

from dataclasses import dataclass
from datetime import date, datetime
from typing import Literal, Protocol

from app.analysis.best_efforts import TrackPoint

# Stable error codes -> fixed, secret-free user messages. Raw error texts from the library
# are never stored or returned.
ERROR_MESSAGES: dict[str, str] = {
    "auth_failed": "Provider login failed. Please check your credentials.",
    "mfa_invalid": "The verification code was not accepted. Please try again.",
    "mfa_expired": "The MFA login has expired. Please restart the connection.",
    "rate_limited": (
        "The provider is limiting or blocking requests. Please try again later or import FIT files."
    ),
    "unavailable": (
        "The provider is currently unreachable or rejects the unofficial integration "
        "(e.g. bot protection/CAPTCHA). Please try again later or import FIT files."
    ),
    "not_connected": "No provider connection. Please connect first.",
    "session_expired": "The provider session has expired. Please reconnect.",
    "invalid_file": "The file is not a valid FIT activity file.",
    "interrupted": "The job was interrupted or timed out. Please try again.",
    "internal": "Unexpected error. Please try again later.",
}


class ProviderError(Exception):
    def __init__(self, code: str):
        super().__init__(code)
        self.code = code if code in ERROR_MESSAGES else "internal"

    @property
    def message(self) -> str:
        return ERROR_MESSAGES[self.code]


@dataclass(frozen=True, slots=True)
class ActivitySummary:
    external_id: str
    activity_type: str
    start_time: datetime
    duration_s: float
    distance_m: float


@dataclass(slots=True)
class ActivityDetails:
    points: list[TrackPoint]


@dataclass(frozen=True, slots=True)
class ConnectResult:
    status: Literal["connected", "mfa_required"]
    tokens: str | None = None  # serialized session, memory only; caller encrypts
    mfa_state: str | None = None  # serialized intermediate state of the MFA login


class ProviderSession(Protocol):
    def sync_activities(self, since: date, until: date) -> list[ActivitySummary]: ...
    def fetch_activity_details(self, external_id: str) -> ActivityDetails: ...
    def export_tokens(self) -> str:
        """Current token state (possibly renewed by the library)."""
        ...


class ActivityProvider(Protocol):
    name: str

    def connect(self, email: str, password: str) -> ConnectResult:
        """Login. The password is not retained. With MFA: status='mfa_required'.

        Garmin sends the MFA code during the login itself; a separate
        request_mfa_challenge does not exist in the library (see README).
        """
        ...

    def complete_mfa(self, mfa_state: str, code: str) -> ConnectResult: ...
    def open_session(self, tokens: str) -> ProviderSession: ...
    def disconnect(self, tokens: str | None) -> None: ...

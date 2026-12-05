"""Provider-Schnittstelle. Der Rest der Anwendung kennt keine Bibliotheksdetails."""

from dataclasses import dataclass
from datetime import date, datetime
from typing import Literal, Protocol

from app.analysis.best_efforts import TrackPoint

# Stabile Fehlercodes -> feste, geheimnisfreie Nutzermeldungen. Rohe Fehlertexte der Bibliothek
# werden nie gespeichert oder ausgeliefert.
ERROR_MESSAGES: dict[str, str] = {
    "auth_failed": "Anmeldung bei Garmin fehlgeschlagen. Bitte Zugangsdaten prüfen.",
    "mfa_invalid": "Der Bestätigungscode wurde nicht akzeptiert. Bitte erneut versuchen.",
    "mfa_expired": "Die MFA-Anmeldung ist abgelaufen. Bitte die Verbindung neu starten.",
    "rate_limited": (
        "Garmin begrenzt oder blockiert die Anfragen. Bitte später erneut versuchen "
        "oder FIT-Dateien importieren."
    ),
    "unavailable": (
        "Garmin ist derzeit nicht erreichbar oder lehnt die inoffizielle Anbindung ab "
        "(z. B. Bot-Schutz/CAPTCHA). Bitte später erneut versuchen oder FIT-Dateien importieren."
    ),
    "not_connected": "Keine Garmin-Verbindung vorhanden. Bitte zuerst verbinden.",
    "session_expired": "Die Garmin-Sitzung ist abgelaufen. Bitte erneut verbinden.",
    "invalid_file": "Die Datei ist keine gültige FIT-Aktivitätsdatei.",
    "internal": "Unerwarteter Fehler. Bitte später erneut versuchen.",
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
    summary: ActivitySummary
    points: list[TrackPoint]


@dataclass(frozen=True, slots=True)
class ConnectResult:
    status: Literal["connected", "mfa_required"]
    tokens: str | None = None  # serialisierte Sitzung, nur im Speicher; Aufrufer verschlüsselt
    mfa_state: str | None = None  # serialisierter Zwischenzustand der MFA-Anmeldung


class ProviderSession(Protocol):
    def sync_activities(self, since: date, until: date) -> list[ActivitySummary]: ...
    def fetch_activity_details(self, external_id: str) -> ActivityDetails: ...
    def export_tokens(self) -> str:
        """Aktueller Token-Stand (ggf. von der Bibliothek erneuert)."""
        ...


class ActivityProvider(Protocol):
    name: str

    def connect(self, email: str, password: str) -> ConnectResult:
        """Anmeldung. Das Passwort wird nicht aufbewahrt. Bei MFA: status='mfa_required'.

        Garmin sendet den MFA-Code bereits während der Anmeldung; ein separates
        request_mfa_challenge existiert in der Bibliothek nicht (siehe README).
        """
        ...

    def complete_mfa(self, mfa_state: str, code: str) -> ConnectResult: ...
    def open_session(self, tokens: str) -> ProviderSession: ...
    def disconnect(self, tokens: str | None) -> None: ...

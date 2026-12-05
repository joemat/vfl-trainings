"""Redaktion von Geheimnissen in Logs und Fehlermeldungen."""

import logging
import re

REDACTED = "[REDACTED]"

_SENSITIVE_KEYS = (
    "password|passwd|pwd|secret|token|access_token|refresh_token|di_token|di_refresh_token|"
    "jwt|authorization|cookie|set-cookie|csrf|mfa|mfa_code|otp|verification_code|ticket|api_key|client_state|"
    "encryption_key"
)
# key=value, key: value, "key": "value", 'key': 'value'
_KV = re.compile(
    rf"""(?P<key>["']?(?:{_SENSITIVE_KEYS})["']?\s*[:=]\s*)(?P<val>"[^"]*"|'[^']*'|[^\s,&;}}\]]+)""",
    re.IGNORECASE,
)
_BEARER = re.compile(r"(?i)\b(bearer|basic)\s+[A-Za-z0-9._~+/=-]+")
_JWT = re.compile(r"\beyJ[A-Za-z0-9_-]{8,}\.[A-Za-z0-9_-]{8,}\.[A-Za-z0-9_-]*")
_EMAIL = re.compile(r"[A-Za-z0-9._%+-]+@[A-Za-z0-9.-]+\.[A-Za-z]{2,}")


def redact(text: str) -> str:
    text = _BEARER.sub(lambda m: f"{m.group(1)} {REDACTED}", text)
    text = _KV.sub(lambda m: f"{m.group('key')}{REDACTED}", text)
    text = _JWT.sub(REDACTED, text)
    return _EMAIL.sub(REDACTED, text)


class RedactingFilter(logging.Filter):
    def filter(self, record: logging.LogRecord) -> bool:
        try:
            message = record.getMessage()
        except Exception:  # noqa: BLE001 - kaputte Format-Argumente dürfen nichts leaken
            message = str(record.msg)
        record.msg = redact(message)
        record.args = None
        if record.exc_info:
            # Tracebacks können Geheimnisse enthalten (z. B. Request-Daten): nur Typ behalten.
            record.exc_text = f"{record.exc_info[0].__name__ if record.exc_info[0] else 'Error'}"
            record.exc_info = None
        return True


def configure_logging(level: int = logging.INFO) -> None:
    logging.basicConfig(level=level, format="%(asctime)s %(levelname)s %(name)s %(message)s")
    flt = RedactingFilter()
    root = logging.getLogger()
    for handler in root.handlers:
        if not any(isinstance(f, RedactingFilter) for f in handler.filters):
            handler.addFilter(flt)

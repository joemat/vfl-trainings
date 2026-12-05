"""Garmin-Verbindung je Nutzer. Alle Abfragen sind auf user_id eingeschränkt."""

import logging
import uuid
from datetime import timedelta

from sqlalchemy import delete, select
from sqlalchemy.orm import Session

from app.config import Settings
from app.db.base import utcnow
from app.db.models import ProviderConnection
from app.providers.base import ActivityProvider, ConnectResult, ProviderError
from app.security.crypto import CryptoError, TokenCipher

logger = logging.getLogger(__name__)
PROVIDER = "garmin"
PURPOSE_TOKENS = "provider-tokens"
PURPOSE_MFA = "provider-mfa"


def get_connection(db: Session, user_id: uuid.UUID) -> ProviderConnection | None:
    return db.scalar(
        select(ProviderConnection).where(
            ProviderConnection.user_id == user_id, ProviderConnection.provider == PROVIDER
        )
    )


def _store(
    db: Session,
    user_id: uuid.UUID,
    result: ConnectResult,
    cipher: TokenCipher,
    settings: Settings,
) -> ProviderConnection:
    conn = get_connection(db, user_id) or ProviderConnection(user_id=user_id, provider=PROVIDER)
    conn.last_error_code = None
    if result.status == "mfa_required":
        assert result.mfa_state is not None
        conn.status = "mfa_pending"
        conn.encrypted_tokens = None
        conn.encrypted_mfa_state = cipher.encrypt(result.mfa_state, user_id, PURPOSE_MFA)
        conn.mfa_expires_at = utcnow() + timedelta(minutes=settings.mfa_ttl_minutes)
    else:
        assert result.tokens is not None
        conn.status = "connected"
        conn.encrypted_tokens = cipher.encrypt(result.tokens, user_id, PURPOSE_TOKENS)
        conn.encrypted_mfa_state = None
        conn.mfa_expires_at = None
        conn.connected_at = utcnow()
    db.add(conn)
    db.commit()
    return conn


def connect(
    db: Session,
    user_id: uuid.UUID,
    email: str,
    password: str,
    provider: ActivityProvider,
    cipher: TokenCipher,
    settings: Settings,
) -> ProviderConnection:
    """Meldet bei Garmin an. Das Passwort wird nicht gespeichert und nicht geloggt."""
    result = provider.connect(email, password)
    return _store(db, user_id, result, cipher, settings)


def complete_mfa(
    db: Session,
    user_id: uuid.UUID,
    code: str,
    provider: ActivityProvider,
    cipher: TokenCipher,
    settings: Settings,
) -> ProviderConnection:
    conn = get_connection(db, user_id)
    if conn is None or conn.status != "mfa_pending" or conn.encrypted_mfa_state is None:
        raise ProviderError("mfa_expired")
    if conn.mfa_expires_at is None or conn.mfa_expires_at <= utcnow():
        db.delete(conn)
        db.commit()
        raise ProviderError("mfa_expired")
    try:
        state = cipher.decrypt(conn.encrypted_mfa_state, user_id, PURPOSE_MFA)
    except CryptoError:
        db.delete(conn)
        db.commit()
        raise ProviderError("mfa_expired") from None
    result = provider.complete_mfa(state, code)  # bei falschem Code bleibt der Zustand bestehen
    return _store(db, user_id, result, cipher, settings)


def load_tokens(conn: ProviderConnection, cipher: TokenCipher) -> str:
    if conn.status != "connected" or conn.encrypted_tokens is None:
        raise ProviderError("not_connected")
    try:
        return cipher.decrypt(conn.encrypted_tokens, conn.user_id, PURPOSE_TOKENS)
    except CryptoError:
        raise ProviderError("session_expired") from None


def save_tokens(db: Session, conn: ProviderConnection, tokens: str, cipher: TokenCipher) -> None:
    conn.encrypted_tokens = cipher.encrypt(tokens, conn.user_id, PURPOSE_TOKENS)
    db.commit()


def mark_error(db: Session, conn: ProviderConnection, code: str) -> None:
    conn.last_error_code = code
    if code in ("session_expired", "not_connected", "auth_failed"):
        conn.status = "error"
        conn.encrypted_tokens = None
    db.commit()


def disconnect(
    db: Session, user_id: uuid.UUID, provider: ActivityProvider, cipher: TokenCipher
) -> None:
    """Trennt die Verbindung und löscht Tokens/MFA-Zustand (die ganze Zeile)."""
    conn = get_connection(db, user_id)
    if conn is None:
        return
    tokens: str | None = None
    if conn.encrypted_tokens:
        try:
            tokens = cipher.decrypt(conn.encrypted_tokens, user_id, PURPOSE_TOKENS)
        except CryptoError:
            tokens = None
    db.execute(
        delete(ProviderConnection).where(
            ProviderConnection.id == conn.id, ProviderConnection.user_id == user_id
        )
    )
    db.commit()
    try:
        provider.disconnect(tokens)
    except Exception as exc:  # noqa: BLE001 - lokal ist bereits alles gelöscht
        logger.warning("Provider-Disconnect fehlgeschlagen: %s", type(exc).__name__)

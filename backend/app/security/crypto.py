"""Anwendungsseitige Verschlüsselung (AES-256-GCM) für Garmin-Tokens.

Der Schlüssel kommt ausschließlich aus der Konfiguration (Umgebung/Secret-Store), nie aus der
Datenbank. Die Nutzer-ID wird als Associated Data gebunden: Ein Chiffrat lässt sich nicht
einem anderen Nutzer unterschieben.
"""

import base64
import os
import uuid

from cryptography.exceptions import InvalidTag
from cryptography.hazmat.primitives.ciphers.aead import AESGCM

_VERSION = b"\x01"
_NONCE_LEN = 12


class CryptoError(Exception):
    pass


def generate_key() -> str:
    return base64.urlsafe_b64encode(os.urandom(32)).decode()


class TokenCipher:
    def __init__(self, keys: str):
        self._keys: list[bytes] = []
        for raw in (k.strip() for k in keys.split(",")):
            if not raw:
                continue
            try:
                key = base64.urlsafe_b64decode(raw.encode())
            except ValueError as exc:
                raise CryptoError("TOKEN_ENCRYPTION_KEY ist nicht gültig base64-kodiert.") from exc
            if len(key) != 32:
                raise CryptoError("TOKEN_ENCRYPTION_KEY muss 32 Byte lang sein.")
            self._keys.append(key)
        if not self._keys:
            raise CryptoError(
                "TOKEN_ENCRYPTION_KEY ist nicht gesetzt. Erzeugen mit: "
                'python -c "from app.security.crypto import generate_key; print(generate_key())"'
            )

    @staticmethod
    def _aad(user_id: uuid.UUID, purpose: str) -> bytes:
        return f"{purpose}:{user_id}".encode()

    def encrypt(self, plaintext: str, user_id: uuid.UUID, purpose: str) -> bytes:
        nonce = os.urandom(_NONCE_LEN)
        ct = AESGCM(self._keys[0]).encrypt(nonce, plaintext.encode(), self._aad(user_id, purpose))
        return _VERSION + nonce + ct

    def decrypt(self, blob: bytes, user_id: uuid.UUID, purpose: str) -> str:
        if not blob or blob[:1] != _VERSION:
            raise CryptoError("Unbekanntes Chiffrat-Format.")
        nonce, ct = blob[1 : 1 + _NONCE_LEN], blob[1 + _NONCE_LEN :]
        for key in self._keys:
            try:
                return AESGCM(key).decrypt(nonce, ct, self._aad(user_id, purpose)).decode()
            except InvalidTag:
                continue
        raise CryptoError("Chiffrat konnte nicht entschlüsselt werden.")

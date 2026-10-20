"""Credential encryption, password hashing, and opaque token digests."""

from __future__ import annotations

import base64
import hashlib
import hmac
import os
import secrets

from argon2 import PasswordHasher
from argon2.exceptions import InvalidHashError, VerificationError, VerifyMismatchError
from cryptography.hazmat.primitives.ciphers.aead import AESGCM

from agent_factory.config import Settings
from agent_factory.errors import ConfigError

_hasher = PasswordHasher()
_KEY_INFO = b"agent-factory/credentials/v1"


class CredentialCipher:
    """AES-256-GCM with a key derived from DATA_ENCRYPTION_KEY. Ciphertext = v1:nonce:ct (base64)."""

    def __init__(self, master_key: str) -> None:
        raw = master_key.strip()
        if len(raw) < 32:
            raise ConfigError("DATA_ENCRYPTION_KEY must be at least 32 characters (openssl rand -hex 32)")
        self._key = hmac.new(raw.encode("utf-8"), _KEY_INFO, hashlib.sha256).digest()

    def encrypt(self, plaintext: str) -> str:
        nonce = os.urandom(12)
        ciphertext = AESGCM(self._key).encrypt(nonce, plaintext.encode("utf-8"), _KEY_INFO)
        return "v1:" + base64.urlsafe_b64encode(nonce + ciphertext).decode("ascii")

    def decrypt(self, token: str) -> str:
        version, _, payload = token.partition(":")
        if version != "v1":
            raise ConfigError("unsupported credential ciphertext version")
        blob = base64.urlsafe_b64decode(payload.encode("ascii"))
        return AESGCM(self._key).decrypt(blob[:12], blob[12:], _KEY_INFO).decode("utf-8")


def cipher_from_settings(settings: Settings) -> CredentialCipher:
    return CredentialCipher(settings.data_encryption_key.get_secret_value())


def hash_password(password: str) -> str:
    return _hasher.hash(password)


def verify_password(password_hash: str, password: str) -> bool:
    try:
        return _hasher.verify(password_hash, password)
    except (VerifyMismatchError, VerificationError, InvalidHashError):
        return False


def new_token(nbytes: int = 32) -> str:
    return secrets.token_urlsafe(nbytes)


def token_digest(secret: str, token: str) -> str:
    """Server-side lookup key for a session token or link code; the raw token is never stored."""
    return hmac.new(secret.encode("utf-8"), token.encode("utf-8"), hashlib.sha256).hexdigest()


def constant_time_equals(a: str, b: str) -> bool:
    return hmac.compare_digest(a.encode("utf-8"), b.encode("utf-8"))


def new_link_code() -> str:
    """Human-typeable one-time code: 8 characters, no ambiguous glyphs."""
    alphabet = "ABCDEFGHJKMNPQRSTUVWXYZ23456789"
    return "".join(secrets.choice(alphabet) for _ in range(8))

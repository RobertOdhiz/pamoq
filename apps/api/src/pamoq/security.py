"""Passwords, session tokens, secret encryption and Metabase embed signing."""

import hashlib
import secrets
import time

import jwt
from argon2 import PasswordHasher
from argon2.exceptions import InvalidHashError, VerifyMismatchError
from cryptography.fernet import Fernet, InvalidToken

_hasher = PasswordHasher()


def hash_password(password: str) -> str:
    return _hasher.hash(password)


def verify_password(password_hash: str, password: str) -> bool:
    try:
        return _hasher.verify(password_hash, password)
    except (VerifyMismatchError, InvalidHashError):
        return False


def new_session_token() -> tuple[str, str]:
    """Returns (raw token for the cookie, sha256 hash for the database)."""
    raw = secrets.token_urlsafe(32)
    return raw, hash_token(raw)


def hash_token(raw: str) -> str:
    return hashlib.sha256(raw.encode()).hexdigest()


class Vault:
    """Encrypts secrets at rest (tenant DB passwords now, platform API keys later).

    The master key comes from the environment for local dev; in production it moves to a
    secrets manager. Fernet = AES-128-CBC + HMAC-SHA256, with the key rotatable via MultiFernet later.
    """

    def __init__(self, master_key: str):
        self._f = Fernet(master_key.encode())

    def encrypt(self, plaintext: str) -> str:
        return self._f.encrypt(plaintext.encode()).decode()

    def decrypt(self, token: str) -> str:
        try:
            return self._f.decrypt(token.encode()).decode()
        except InvalidToken as e:
            raise ValueError("Could not decrypt secret: wrong master key or corrupted data") from e


def sign_dashboard_embed(secret: str, dashboard_id: int, params: dict | None = None,
                         ttl_seconds: int = 3600) -> str:
    """Metabase static embedding token. Only the api knows the secret."""
    payload = {
        "resource": {"dashboard": dashboard_id},
        "params": params or {},
        "exp": int(time.time()) + ttl_seconds,
    }
    return jwt.encode(payload, secret, algorithm="HS256")

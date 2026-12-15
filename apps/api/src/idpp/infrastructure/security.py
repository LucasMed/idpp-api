"""Security and time adapters backed by the existing local utilities."""

from __future__ import annotations

import secrets
from datetime import UTC, datetime

from idpp.security import (
    dummy_password_hash,
    hash_password,
    hash_session_token,
    new_session_token,
    verify_password,
)


class Argon2PasswordHasher:
    def hash(self, password: str) -> str:
        return hash_password(password)

    def verify(self, password_hash: str, password: str) -> bool:
        return verify_password(password_hash, password)

    def dummy_hash(self) -> str:
        return dummy_password_hash()


class SecretsTokenService:
    def new_session_token(self) -> str:
        return new_session_token()

    def hash_session_token(self, token: str) -> str:
        return hash_session_token(token)


class SecretsPasswordGenerator:
    def generate(self) -> str:
        return secrets.token_urlsafe(18)


class SystemClock:
    def now(self) -> datetime:
        return datetime.now(UTC)

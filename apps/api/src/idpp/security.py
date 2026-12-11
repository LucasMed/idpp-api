from __future__ import annotations

import hmac
import secrets
from functools import lru_cache
from hashlib import sha256

from argon2 import PasswordHasher
from argon2.exceptions import Argon2Error, InvalidHashError, VerifyMismatchError

_password_hasher = PasswordHasher()


def hash_password(password: str) -> str:
    if not password or len(password.encode("utf-8")) > 1024:
        raise ValueError("Password must contain between 1 and 1024 UTF-8 bytes.")
    return _password_hasher.hash(password)


def verify_password(password_hash: str, password: str) -> bool:
    try:
        return _password_hasher.verify(password_hash, password)
    except (Argon2Error, InvalidHashError, VerifyMismatchError):
        return False


@lru_cache(maxsize=1)
def dummy_password_hash() -> str:
    return _password_hasher.hash(secrets.token_urlsafe(32))


def new_session_token() -> str:
    return secrets.token_urlsafe(32)


def hash_session_token(token: str) -> str:
    return sha256(token.encode("utf-8")).hexdigest()


def csrf_token_for_login(nonce: str, secret: str) -> str:
    message = b"idpp:login:" + nonce.encode("utf-8")
    return hmac.new(secret.encode("utf-8"), message, sha256).hexdigest()


def csrf_token_for_session(token: str, secret: str) -> str:
    message = b"idpp:session:" + token.encode("utf-8")
    return hmac.new(secret.encode("utf-8"), message, sha256).hexdigest()


def csrf_token_matches(expected: str, supplied: str | None) -> bool:
    if not supplied:
        return False
    try:
        return hmac.compare_digest(expected.encode("ascii"), supplied.encode("ascii"))
    except (UnicodeEncodeError, TypeError):
        return False

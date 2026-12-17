"""Typed errors raised by authentication use cases."""

from __future__ import annotations


class InvalidCredentials(Exception):
    """The supplied username or password is not valid."""


class InvalidCurrentPassword(Exception):
    """The current password does not match the stored hash."""


class Unauthenticated(Exception):
    """The request has no valid, active session."""


class PasswordChangeRequired(Exception):
    """The account must change its temporary password before continuing."""


class InvalidRefreshToken(Exception):
    """The supplied refresh token is unknown, expired, revoked, or invalid."""


class RefreshTokenReuseDetected(InvalidRefreshToken):
    """An already-rotated refresh token was presented again."""


class LoginThrottled(Exception):
    """Too many recent failed login attempts for the supplied username."""

    def __init__(self, retry_after_seconds: int) -> None:
        super().__init__("Too many login attempts.")
        self.retry_after_seconds = retry_after_seconds

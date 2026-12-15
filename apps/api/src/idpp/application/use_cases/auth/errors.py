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

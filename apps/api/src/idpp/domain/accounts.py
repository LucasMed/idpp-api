"""Account domain entity and invariants."""

from __future__ import annotations

from collections.abc import Sequence
from dataclasses import dataclass
from uuid import UUID


class UsernameAlreadyExists(Exception):
    """A normalized username is already taken."""


class UserNotFound(Exception):
    """The requested user account does not exist."""


class LastActiveAdministrator(Exception):
    """Removing this account would leave no active administrator."""


@dataclass(frozen=True)
class Account:
    id: UUID
    username: str
    username_normalized: str
    role: str
    is_active: bool
    must_change_password: bool
    password_hash: str


@dataclass(frozen=True)
class AccountSnapshot:
    id: UUID
    username: str
    role: str
    is_active: bool


def account_snapshot(account: Account) -> AccountSnapshot:
    return AccountSnapshot(
        id=account.id,
        username=account.username,
        role=account.role,
        is_active=account.is_active,
    )


def ensure_last_active_administrator_preserved(active_administrator_ids: Sequence[UUID]) -> None:
    if len(active_administrator_ids) <= 1:
        raise LastActiveAdministrator

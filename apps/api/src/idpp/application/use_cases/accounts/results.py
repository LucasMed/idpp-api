"""Result types returned by account administration use cases."""

from __future__ import annotations

from dataclasses import dataclass

from idpp.domain.accounts import Account


@dataclass(frozen=True)
class CreateUserResult:
    user: Account
    temporary_password: str | None

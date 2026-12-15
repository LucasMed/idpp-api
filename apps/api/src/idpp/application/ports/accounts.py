"""Ports required by the account administration use cases."""

from __future__ import annotations

from typing import Protocol
from uuid import UUID

from idpp.domain.accounts import Account


class AccountRepository(Protocol):
    def get_by_id(self, user_id: UUID) -> Account | None: ...

    def username_taken(
        self,
        username_normalized: str,
        *,
        exclude_user_id: UUID | None = None,
    ) -> bool: ...

    def list_active_administrator_ids(self, *, for_update: bool) -> list[UUID]: ...

    def create(self, account: Account) -> Account: ...

    def save(self, account: Account) -> Account: ...


class PasswordGenerator(Protocol):
    def generate(self) -> str: ...

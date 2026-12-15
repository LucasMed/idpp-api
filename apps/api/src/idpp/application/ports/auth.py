"""Ports required by the authentication use cases."""

from __future__ import annotations

from dataclasses import dataclass
from datetime import datetime
from typing import Protocol
from uuid import UUID

from idpp.domain.enums import UserRole


@dataclass(frozen=True)
class UserRecord:
    id: UUID
    username: str
    role: UserRole | str
    is_active: bool
    must_change_password: bool
    password_hash: str


@dataclass(frozen=True)
class SessionRecord:
    id: UUID
    user_id: UUID
    token_hash: str
    expires_at: datetime
    revoked_at: datetime | None


class UserRepository(Protocol):
    def find_by_username_normalized(self, username_normalized: str) -> UserRecord | None: ...

    def get_by_id(self, user_id: UUID) -> UserRecord | None: ...

    def update_password(
        self,
        user_id: UUID,
        *,
        password_hash: str,
        must_change_password: bool,
    ) -> None: ...


class SessionRepository(Protocol):
    def create(
        self,
        *,
        user_id: UUID,
        token_hash: str,
        expires_at: datetime,
    ) -> SessionRecord: ...

    def find_by_token_hash(self, token_hash: str) -> SessionRecord | None: ...

    def get(self, session_id: UUID) -> SessionRecord | None: ...

    def revoke(self, session_id: UUID, revoked_at: datetime) -> None: ...

    def revoke_all_for_user(self, user_id: UUID, revoked_at: datetime) -> None: ...


class PermissionRepository(Protocol):
    def permissions_for_role(self, role: UserRole | str) -> frozenset[str]: ...


class PasswordHasher(Protocol):
    def hash(self, password: str) -> str: ...

    def verify(self, password_hash: str, password: str) -> bool: ...

    def dummy_hash(self) -> str: ...


class TokenService(Protocol):
    def new_session_token(self) -> str: ...

    def hash_session_token(self, token: str) -> str: ...


class Clock(Protocol):
    def now(self) -> datetime: ...

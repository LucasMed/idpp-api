"""Ports required by the authentication use cases."""

from __future__ import annotations

from dataclasses import dataclass
from datetime import datetime, timedelta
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
    session_type: str = "cookie"


@dataclass(frozen=True)
class DeviceRefreshTokenRecord:
    id: UUID
    session_id: UUID
    token_hash: str
    expires_at: datetime
    rotated_at: datetime | None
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


class DeviceSessionRepository(Protocol):
    def create_session_with_refresh_token(
        self,
        *,
        user_id: UUID,
        access_token_hash: str,
        access_expires_at: datetime,
        refresh_token_hash: str,
        refresh_expires_at: datetime,
    ) -> tuple[SessionRecord, DeviceRefreshTokenRecord]: ...

    def find_session_by_access_token_hash(self, token_hash: str) -> SessionRecord | None: ...

    def find_refresh_token_by_hash(
        self,
        token_hash: str,
        *,
        for_update: bool = False,
    ) -> DeviceRefreshTokenRecord | None: ...

    def get_session(
        self,
        session_id: UUID,
        *,
        for_update: bool = False,
    ) -> SessionRecord | None: ...

    def rotate_refresh_token(
        self,
        *,
        session_id: UUID,
        previous_refresh_token_id: UUID,
        new_access_token_hash: str,
        access_expires_at: datetime,
        new_refresh_token_hash: str,
        refresh_expires_at: datetime,
        rotated_at: datetime,
    ) -> DeviceRefreshTokenRecord: ...

    def revoke_session(self, session_id: UUID, revoked_at: datetime) -> None: ...


class LoginThrottleRepository(Protocol):
    def retry_after_seconds(
        self,
        username_normalized: str,
        *,
        now: datetime,
        window: timedelta,
        max_attempts: int,
    ) -> int | None: ...

    def record_failure(
        self,
        username_normalized: str,
        *,
        now: datetime,
        window: timedelta,
    ) -> None: ...

    def clear(self, username_normalized: str) -> None: ...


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

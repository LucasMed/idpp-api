"""SQLAlchemy adapters for authentication ports."""

from __future__ import annotations

import math
from datetime import datetime, timedelta
from uuid import UUID

from sqlalchemy import case, delete, select, update
from sqlalchemy.dialects.postgresql import insert as postgresql_insert
from sqlalchemy.orm import Session

from idpp.application.ports.auth import (
    DeviceRefreshTokenRecord,
    SessionRecord,
    UserRecord,
)
from idpp.domain.enums import UserRole, role_code
from idpp.models import (
    AuthSession,
    DeviceLoginAttempt,
    DeviceRefreshToken,
    Role,
    User,
    role_permissions,
)


def _user_record(user: User) -> UserRecord:
    return UserRecord(
        id=user.id,
        username=user.username,
        role=user.role,
        is_active=user.is_active,
        must_change_password=user.must_change_password,
        password_hash=user.password_hash,
    )


def _session_record(auth_session: AuthSession) -> SessionRecord:
    return SessionRecord(
        id=auth_session.id,
        user_id=auth_session.user_id,
        token_hash=auth_session.token_hash,
        expires_at=auth_session.expires_at,
        revoked_at=auth_session.revoked_at,
        session_type=auth_session.session_type,
    )


def _refresh_record(token: DeviceRefreshToken) -> DeviceRefreshTokenRecord:
    return DeviceRefreshTokenRecord(
        id=token.id,
        session_id=token.session_id,
        token_hash=token.token_hash,
        expires_at=token.expires_at,
        rotated_at=token.rotated_at,
        revoked_at=token.revoked_at,
    )


class SqlAlchemyUserRepository:
    def __init__(self, session: Session) -> None:
        self._session = session

    def find_by_username_normalized(self, username_normalized: str) -> UserRecord | None:
        user = self._session.scalar(
            select(User).where(User.username_normalized == username_normalized)
        )
        return _user_record(user) if user is not None else None

    def get_by_id(self, user_id: UUID) -> UserRecord | None:
        user = self._session.get(User, user_id)
        return _user_record(user) if user is not None else None

    def update_password(
        self,
        user_id: UUID,
        *,
        password_hash: str,
        must_change_password: bool,
    ) -> None:
        user = self._session.get(User, user_id)
        if user is None:
            return
        user.password_hash = password_hash
        user.must_change_password = must_change_password
        self._session.flush()


class SqlAlchemySessionRepository:
    def __init__(self, session: Session) -> None:
        self._session = session

    def create(
        self,
        *,
        user_id: UUID,
        token_hash: str,
        expires_at: datetime,
    ) -> SessionRecord:
        auth_session = AuthSession(
            user_id=user_id,
            token_hash=token_hash,
            session_type="cookie",
            expires_at=expires_at,
        )
        self._session.add(auth_session)
        self._session.flush()
        return _session_record(auth_session)

    def find_by_token_hash(self, token_hash: str) -> SessionRecord | None:
        auth_session = self._session.scalar(
            select(AuthSession).where(
                AuthSession.token_hash == token_hash,
                AuthSession.session_type == "cookie",
            )
        )
        return _session_record(auth_session) if auth_session is not None else None

    def get(self, session_id: UUID) -> SessionRecord | None:
        auth_session = self._session.get(AuthSession, session_id)
        return _session_record(auth_session) if auth_session is not None else None

    def revoke(self, session_id: UUID, revoked_at: datetime) -> None:
        self._revoke_refresh_tokens(
            select(AuthSession.id).where(AuthSession.id == session_id),
            revoked_at,
        )
        self._session.execute(
            update(AuthSession)
            .where(
                AuthSession.id == session_id,
                AuthSession.revoked_at.is_(None),
            )
            .values(revoked_at=revoked_at)
        )
        self._session.flush()

    def revoke_all_for_user(self, user_id: UUID, revoked_at: datetime) -> None:
        session_ids = select(AuthSession.id).where(AuthSession.user_id == user_id)
        self._revoke_refresh_tokens(session_ids, revoked_at)
        self._session.execute(
            update(AuthSession)
            .where(
                AuthSession.user_id == user_id,
                AuthSession.revoked_at.is_(None),
            )
            .values(revoked_at=revoked_at)
        )
        self._session.flush()

    def _revoke_refresh_tokens(self, session_ids, revoked_at: datetime) -> None:
        self._session.execute(
            update(DeviceRefreshToken)
            .where(
                DeviceRefreshToken.session_id.in_(session_ids),
                DeviceRefreshToken.revoked_at.is_(None),
            )
            .values(revoked_at=revoked_at)
        )


class SqlAlchemyDeviceSessionRepository:
    def __init__(self, session: Session) -> None:
        self._session = session

    def create_session_with_refresh_token(
        self,
        *,
        user_id: UUID,
        access_token_hash: str,
        access_expires_at: datetime,
        refresh_token_hash: str,
        refresh_expires_at: datetime,
    ) -> tuple[SessionRecord, DeviceRefreshTokenRecord]:
        auth_session = AuthSession(
            user_id=user_id,
            token_hash=access_token_hash,
            session_type="device",
            expires_at=access_expires_at,
        )
        self._session.add(auth_session)
        self._session.flush()
        refresh_token = DeviceRefreshToken(
            session_id=auth_session.id,
            token_hash=refresh_token_hash,
            expires_at=refresh_expires_at,
        )
        self._session.add(refresh_token)
        self._session.flush()
        return _session_record(auth_session), _refresh_record(refresh_token)

    def find_session_by_access_token_hash(self, token_hash: str) -> SessionRecord | None:
        auth_session = self._session.scalar(
            select(AuthSession).where(
                AuthSession.token_hash == token_hash,
                AuthSession.session_type == "device",
            )
        )
        return _session_record(auth_session) if auth_session is not None else None

    def find_refresh_token_by_hash(
        self,
        token_hash: str,
        *,
        for_update: bool = False,
    ) -> DeviceRefreshTokenRecord | None:
        statement = select(DeviceRefreshToken).where(DeviceRefreshToken.token_hash == token_hash)
        if for_update:
            statement = statement.with_for_update()
        token = self._session.scalar(statement)
        return _refresh_record(token) if token is not None else None

    def get_session(self, session_id: UUID, *, for_update: bool = False) -> SessionRecord | None:
        statement = select(AuthSession).where(
            AuthSession.id == session_id,
            AuthSession.session_type == "device",
        )
        if for_update:
            statement = statement.with_for_update()
        auth_session = self._session.scalar(statement)
        return _session_record(auth_session) if auth_session is not None else None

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
    ) -> DeviceRefreshTokenRecord:
        previous = self._session.get(DeviceRefreshToken, previous_refresh_token_id)
        if previous is None:
            raise RuntimeError("Refresh token to rotate does not exist.")
        previous.rotated_at = rotated_at

        auth_session = self._session.get(AuthSession, session_id)
        if auth_session is None or auth_session.session_type != "device":
            raise RuntimeError("Device session to rotate does not exist.")
        auth_session.token_hash = new_access_token_hash
        auth_session.expires_at = access_expires_at

        refresh_token = DeviceRefreshToken(
            session_id=session_id,
            token_hash=new_refresh_token_hash,
            expires_at=refresh_expires_at,
        )
        self._session.add(refresh_token)
        self._session.flush()
        return _refresh_record(refresh_token)

    def revoke_session(self, session_id: UUID, revoked_at: datetime) -> None:
        self._session.execute(
            update(DeviceRefreshToken)
            .where(
                DeviceRefreshToken.session_id == session_id,
                DeviceRefreshToken.revoked_at.is_(None),
            )
            .values(revoked_at=revoked_at)
        )
        self._session.execute(
            update(AuthSession)
            .where(
                AuthSession.id == session_id,
                AuthSession.session_type == "device",
                AuthSession.revoked_at.is_(None),
            )
            .values(revoked_at=revoked_at)
        )
        self._session.flush()


class SqlAlchemyLoginThrottleRepository:
    def __init__(self, session: Session) -> None:
        self._session = session

    def claim_attempt(
        self,
        username_normalized: str,
        *,
        now: datetime,
        window: timedelta,
        max_attempts: int,
    ) -> int | None:
        cutoff = now - window
        window_expired = DeviceLoginAttempt.window_started_at <= cutoff
        statement = (
            postgresql_insert(DeviceLoginAttempt)
            .values(
                username_normalized=username_normalized,
                failed_attempts=1,
                window_started_at=now,
            )
            .on_conflict_do_update(
                index_elements=[DeviceLoginAttempt.username_normalized],
                set_={
                    "failed_attempts": case(
                        (window_expired, 1),
                        else_=DeviceLoginAttempt.failed_attempts + 1,
                    ),
                    "window_started_at": case(
                        (window_expired, now),
                        else_=DeviceLoginAttempt.window_started_at,
                    ),
                },
                where=window_expired | (DeviceLoginAttempt.failed_attempts < max_attempts),
            )
            .returning(DeviceLoginAttempt.username_normalized)
        )
        if self._session.execute(statement).first() is not None:
            self._session.flush()
            return None
        attempt = self._session.get(DeviceLoginAttempt, username_normalized)
        if attempt is None:
            return None
        window_end = attempt.window_started_at + window
        return max(1, math.ceil((window_end - now).total_seconds()))

    def clear(self, username_normalized: str) -> None:
        self._session.execute(
            delete(DeviceLoginAttempt).where(
                DeviceLoginAttempt.username_normalized == username_normalized
            )
        )
        self._session.flush()


class SqlAlchemyPermissionRepository:
    def __init__(self, session: Session) -> None:
        self._session = session

    def permissions_for_role(self, role: UserRole | str) -> frozenset[str]:
        statement = (
            select(role_permissions.c.permission_code)
            .join(Role, role_permissions.c.role_code == Role.code)
            .where(
                role_permissions.c.role_code == role_code(role),
                Role.is_active.is_(True),
            )
        )
        return frozenset(self._session.scalars(statement).all())

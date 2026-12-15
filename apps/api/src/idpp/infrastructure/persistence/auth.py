"""SQLAlchemy adapters for authentication ports."""

from __future__ import annotations

from datetime import datetime
from uuid import UUID

from sqlalchemy import select, update
from sqlalchemy.orm import Session

from idpp.application.ports.auth import SessionRecord, UserRecord
from idpp.domain.enums import UserRole, role_code
from idpp.models import AuthSession, Role, User, role_permissions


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
            expires_at=expires_at,
        )
        self._session.add(auth_session)
        self._session.flush()
        return _session_record(auth_session)

    def find_by_token_hash(self, token_hash: str) -> SessionRecord | None:
        auth_session = self._session.scalar(
            select(AuthSession).where(AuthSession.token_hash == token_hash)
        )
        return _session_record(auth_session) if auth_session is not None else None

    def get(self, session_id: UUID) -> SessionRecord | None:
        auth_session = self._session.get(AuthSession, session_id)
        return _session_record(auth_session) if auth_session is not None else None

    def revoke(self, session_id: UUID, revoked_at: datetime) -> None:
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
        self._session.execute(
            update(AuthSession)
            .where(
                AuthSession.user_id == user_id,
                AuthSession.revoked_at.is_(None),
            )
            .values(revoked_at=revoked_at)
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

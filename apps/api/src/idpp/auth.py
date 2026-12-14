from __future__ import annotations

from collections.abc import Callable
from dataclasses import dataclass, field
from datetime import UTC, datetime, timedelta
from typing import Annotated
from uuid import UUID

from fastapi import Depends, Header, HTTPException, Request, status
from sqlalchemy import select
from sqlalchemy.orm import Session

from idpp.config import Settings
from idpp.db import DbSession
from idpp.domain.enums import UserRole, role_code
from idpp.models import AuthSession, Role, User, role_permissions
from idpp.permissions import PermissionCode
from idpp.security import (
    csrf_token_for_login,
    csrf_token_for_session,
    csrf_token_matches,
    hash_session_token,
)

PASSWORD_CHANGE_ALLOWED_PATHS = frozenset(
    {"/auth/csrf", "/auth/me", "/auth/change-password", "/auth/logout"}
)


@dataclass(frozen=True)
class AuthenticatedActor:
    user_id: UUID
    username: str
    role: UserRole | str
    session_id: UUID
    session_token: str = field(repr=False)


def get_current_actor(
    request: Request,
    db: DbSession,
) -> AuthenticatedActor:
    settings: Settings = request.app.state.settings
    raw_token = request.cookies.get(settings.session_cookie_name)
    if not raw_token:
        raise HTTPException(status_code=status.HTTP_401_UNAUTHORIZED)

    auth_session = db.scalar(
        select(AuthSession).where(AuthSession.token_hash == hash_session_token(raw_token))
    )
    now = datetime.now(UTC)
    if (
        auth_session is None
        or auth_session.revoked_at is not None
        or auth_session.expires_at <= now
    ):
        raise HTTPException(status_code=status.HTTP_401_UNAUTHORIZED)

    user = db.get(User, auth_session.user_id)
    if user is None or not user.is_active:
        raise HTTPException(status_code=status.HTTP_401_UNAUTHORIZED)
    if user.must_change_password and request.url.path not in PASSWORD_CHANGE_ALLOWED_PATHS:
        raise HTTPException(
            status_code=status.HTTP_403_FORBIDDEN,
            detail="Change your temporary password before continuing.",
        )

    return AuthenticatedActor(
        user_id=user.id,
        username=user.username,
        role=user.role,
        session_id=auth_session.id,
        session_token=raw_token,
    )


CurrentActor = Annotated[AuthenticatedActor, Depends(get_current_actor)]


def permissions_for_role(db: Session, role: UserRole | str) -> frozenset[str]:
    statement = (
        select(role_permissions.c.permission_code)
        .join(Role, role_permissions.c.role_code == Role.code)
        .where(
            role_permissions.c.role_code == role_code(role),
            Role.is_active.is_(True),
        )
    )
    return frozenset(db.scalars(statement).all())


def permissions_for_actor(db: Session, actor: AuthenticatedActor) -> frozenset[str]:
    return permissions_for_role(db, actor.role)


def require_permission(
    permission_code: PermissionCode,
) -> Callable[..., AuthenticatedActor]:
    def permission_dependency(actor: CurrentActor, db: DbSession) -> AuthenticatedActor:
        if permission_code.value not in permissions_for_actor(db, actor):
            raise HTTPException(status_code=status.HTTP_403_FORBIDDEN)
        return actor

    return permission_dependency


def require_csrf(
    request: Request,
    actor: CurrentActor,
    x_csrf_token: Annotated[str | None, Header(alias="X-CSRF-Token")] = None,
) -> None:
    settings: Settings = request.app.state.settings
    expected = csrf_token_for_session(actor.session_token, settings.csrf_secret.get_secret_value())
    if not csrf_token_matches(expected, x_csrf_token):
        raise HTTPException(status_code=status.HTTP_403_FORBIDDEN)


CsrfProtected = Annotated[None, Depends(require_csrf)]


def login_csrf_is_valid(request: Request, supplied: str | None, settings: Settings) -> bool:
    nonce = request.cookies.get(settings.login_nonce_cookie_name)
    if not nonce or not supplied:
        return False
    expected = csrf_token_for_login(nonce, settings.csrf_secret.get_secret_value())
    return csrf_token_matches(expected, supplied)


def new_session_record(
    db: Session,
    user: User,
    token_hash: str,
    ttl_seconds: int,
) -> AuthSession:
    auth_session = AuthSession(
        user_id=user.id,
        token_hash=token_hash,
        expires_at=datetime.now(UTC) + timedelta(seconds=ttl_seconds),
    )
    db.add(auth_session)
    db.flush()
    return auth_session

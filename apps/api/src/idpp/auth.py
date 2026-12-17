from __future__ import annotations

from collections.abc import Callable
from typing import Annotated

from fastapi import Depends, Header, HTTPException, Request, status
from sqlalchemy.orm import Session

from idpp.application.actors import AuthenticatedActor
from idpp.application.use_cases.auth import (
    AuthenticateDeviceSession,
    AuthenticateSession,
    PasswordChangeRequired,
    Unauthenticated,
)
from idpp.config import Settings
from idpp.db import DbSession
from idpp.domain.enums import UserRole
from idpp.infrastructure.persistence.auth import (
    SqlAlchemyDeviceSessionRepository,
    SqlAlchemyPermissionRepository,
    SqlAlchemySessionRepository,
    SqlAlchemyUserRepository,
)
from idpp.infrastructure.security import SecretsTokenService, SystemClock
from idpp.permissions import PermissionCode
from idpp.security import (
    csrf_token_for_login,
    csrf_token_for_session,
    csrf_token_matches,
)


def _extract_bearer_token(authorization: str) -> str | None:
    scheme, separator, credentials = authorization.partition(" ")
    if not separator or scheme.casefold() != "bearer":
        return None
    token = credentials.strip()
    return token or None


def get_current_actor(
    request: Request,
    db: DbSession,
) -> AuthenticatedActor:
    settings: Settings = request.app.state.settings
    authorization = request.headers.get("Authorization")
    if authorization is not None:
        use_case: AuthenticateSession | AuthenticateDeviceSession = AuthenticateDeviceSession(
            sessions=SqlAlchemyDeviceSessionRepository(db),
            users=SqlAlchemyUserRepository(db),
            tokens=SecretsTokenService(),
            clock=SystemClock(),
        )
        raw_token = _extract_bearer_token(authorization)
    else:
        use_case = AuthenticateSession(
            sessions=SqlAlchemySessionRepository(db),
            users=SqlAlchemyUserRepository(db),
            tokens=SecretsTokenService(),
            clock=SystemClock(),
        )
        raw_token = request.cookies.get(settings.session_cookie_name)
    try:
        return use_case.execute(raw_token=raw_token, request_path=request.url.path)
    except Unauthenticated as error:
        raise HTTPException(status_code=status.HTTP_401_UNAUTHORIZED) from error
    except PasswordChangeRequired as error:
        raise HTTPException(
            status_code=status.HTTP_403_FORBIDDEN,
            detail="Change your temporary password before continuing.",
        ) from error


CurrentActor = Annotated[AuthenticatedActor, Depends(get_current_actor)]


def permissions_for_role(db: Session, role: UserRole | str) -> frozenset[str]:
    return SqlAlchemyPermissionRepository(db).permissions_for_role(role)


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
    if actor.auth_method == "bearer":
        return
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

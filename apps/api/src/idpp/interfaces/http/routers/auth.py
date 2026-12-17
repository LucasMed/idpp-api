from __future__ import annotations

import secrets
from datetime import timedelta
from typing import Annotated

from fastapi import APIRouter, Depends, Header, HTTPException, Request, Response, status
from fastapi.responses import JSONResponse

from idpp.application.use_cases.auth import (
    ChangePassword,
    DeviceLogin,
    GetCurrentUser,
    InvalidCredentials,
    InvalidCurrentPassword,
    InvalidRefreshToken,
    Login,
    LoginThrottled,
    Logout,
    LogoutDeviceSession,
    RefreshDeviceSession,
)
from idpp.auth import (
    CurrentActor,
    login_csrf_is_valid,
    require_csrf,
)
from idpp.config import Settings
from idpp.db import DbSession
from idpp.infrastructure.persistence.audit import SqlAlchemyAuditLog
from idpp.infrastructure.persistence.auth import (
    SqlAlchemyDeviceSessionRepository,
    SqlAlchemyLoginThrottleRepository,
    SqlAlchemyPermissionRepository,
    SqlAlchemySessionRepository,
    SqlAlchemyUserRepository,
)
from idpp.infrastructure.security import (
    Argon2PasswordHasher,
    SecretsTokenService,
    SystemClock,
)
from idpp.interfaces.http.presenters import (
    _authenticated_user,
    _clear_login_nonce_cookie,
    _clear_session_cookie,
    _device_token_payload,
    _set_session_cookie,
)
from idpp.schemas import LoginInput, PasswordChangeInput, RefreshTokenInput
from idpp.security import csrf_token_for_login, csrf_token_for_session

router = APIRouter()


@router.get("/auth/login-csrf")
def issue_login_csrf(request: Request, response: Response) -> dict[str, str]:
    settings: Settings = request.app.state.settings
    nonce = secrets.token_urlsafe(32)
    response.set_cookie(
        key=settings.login_nonce_cookie_name,
        value=nonce,
        max_age=300,
        path="/",
        secure=request.url.scheme == "https",
        httponly=True,
        samesite="strict",
    )
    return {"csrf_token": csrf_token_for_login(nonce, settings.csrf_secret.get_secret_value())}


@router.post("/auth/login")
def login(
    payload: LoginInput,
    request: Request,
    response: Response,
    db: DbSession,
    x_csrf_token: Annotated[str | None, Header(alias="X-CSRF-Token")] = None,
) -> dict[str, object]:
    settings: Settings = request.app.state.settings
    if not login_csrf_is_valid(request, x_csrf_token, settings):
        raise HTTPException(status_code=status.HTTP_403_FORBIDDEN)

    use_case = Login(
        users=SqlAlchemyUserRepository(db),
        sessions=SqlAlchemySessionRepository(db),
        permissions=SqlAlchemyPermissionRepository(db),
        hasher=Argon2PasswordHasher(),
        tokens=SecretsTokenService(),
        clock=SystemClock(),
    )
    try:
        result = use_case.execute(
            username=payload.username,
            password=payload.password,
            session_ttl=timedelta(seconds=settings.session_ttl_seconds),
        )
    except InvalidCredentials as error:
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED,
            detail="Invalid username or password.",
        ) from error

    _set_session_cookie(
        response,
        request=request,
        settings=settings,
        token=result.session_token,
        expires_at=result.expires_at,
    )
    _clear_login_nonce_cookie(response, request=request, settings=settings)
    return {
        "user": _authenticated_user(result.user),
        "csrf_token": csrf_token_for_session(
            result.session_token, settings.csrf_secret.get_secret_value()
        ),
    }


@router.post("/auth/device/login")
def device_login(
    payload: LoginInput,
    request: Request,
    db: DbSession,
) -> dict[str, object]:
    settings: Settings = request.app.state.settings
    use_case = DeviceLogin(
        users=SqlAlchemyUserRepository(db),
        sessions=SqlAlchemyDeviceSessionRepository(db),
        throttles=SqlAlchemyLoginThrottleRepository(db),
        permissions=SqlAlchemyPermissionRepository(db),
        hasher=Argon2PasswordHasher(),
        tokens=SecretsTokenService(),
        audit=SqlAlchemyAuditLog(db),
        clock=SystemClock(),
    )
    try:
        result = use_case.execute(
            username=payload.username,
            password=payload.password,
            access_ttl=timedelta(seconds=settings.device_access_token_ttl_seconds),
            refresh_ttl=timedelta(seconds=settings.device_refresh_token_ttl_seconds),
            throttle_limit=settings.device_login_max_attempts,
            throttle_window=timedelta(seconds=settings.device_login_window_seconds),
        )
    except LoginThrottled as error:
        return JSONResponse(
            status_code=status.HTTP_429_TOO_MANY_REQUESTS,
            content={"detail": "Too many login attempts. Try again later."},
            headers={"Retry-After": str(error.retry_after_seconds)},
        )
    except InvalidCredentials:
        return JSONResponse(
            status_code=status.HTTP_401_UNAUTHORIZED,
            content={"detail": "Invalid username or password."},
        )
    return _device_token_payload(result)


@router.post("/auth/device/refresh")
def device_refresh(
    payload: RefreshTokenInput,
    request: Request,
    db: DbSession,
) -> dict[str, object]:
    settings: Settings = request.app.state.settings
    use_case = RefreshDeviceSession(
        users=SqlAlchemyUserRepository(db),
        sessions=SqlAlchemyDeviceSessionRepository(db),
        permissions=SqlAlchemyPermissionRepository(db),
        tokens=SecretsTokenService(),
        audit=SqlAlchemyAuditLog(db),
        clock=SystemClock(),
    )
    try:
        result = use_case.execute(
            refresh_token=payload.refresh_token,
            access_ttl=timedelta(seconds=settings.device_access_token_ttl_seconds),
            refresh_ttl=timedelta(seconds=settings.device_refresh_token_ttl_seconds),
        )
    except InvalidRefreshToken:
        return JSONResponse(
            status_code=status.HTTP_401_UNAUTHORIZED,
            content={"detail": "Invalid refresh token."},
        )
    return _device_token_payload(result)


@router.post("/auth/device/logout", status_code=status.HTTP_204_NO_CONTENT)
def device_logout(actor: CurrentActor, db: DbSession) -> Response:
    if actor.auth_method != "bearer":
        raise HTTPException(
            status_code=status.HTTP_403_FORBIDDEN,
            detail="Device logout requires a bearer-authenticated session.",
        )
    use_case = LogoutDeviceSession(
        sessions=SqlAlchemyDeviceSessionRepository(db),
        audit=SqlAlchemyAuditLog(db),
        clock=SystemClock(),
    )
    use_case.execute(actor)
    return Response(status_code=status.HTTP_204_NO_CONTENT)


@router.get("/auth/csrf")
def get_csrf_token(request: Request, actor: CurrentActor) -> dict[str, str]:
    settings: Settings = request.app.state.settings
    return {
        "csrf_token": csrf_token_for_session(
            actor.session_token, settings.csrf_secret.get_secret_value()
        )
    }


@router.get("/auth/me")
def get_current_user(actor: CurrentActor, db: DbSession) -> dict[str, object]:
    use_case = GetCurrentUser(
        users=SqlAlchemyUserRepository(db),
        permissions=SqlAlchemyPermissionRepository(db),
    )
    return _authenticated_user(use_case.execute(actor))


@router.post("/auth/change-password")
def change_password(
    payload: PasswordChangeInput,
    request: Request,
    response: Response,
    actor: CurrentActor,
    _csrf: Annotated[None, Depends(require_csrf)],
    db: DbSession,
) -> Response:
    use_case = ChangePassword(
        users=SqlAlchemyUserRepository(db),
        sessions=SqlAlchemySessionRepository(db),
        hasher=Argon2PasswordHasher(),
        audit=SqlAlchemyAuditLog(db),
        clock=SystemClock(),
    )
    try:
        use_case.execute(
            actor,
            current_password=payload.current_password,
            new_password=payload.new_password,
        )
    except InvalidCurrentPassword as error:
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED,
            detail="The current password is incorrect.",
        ) from error
    except ValueError as error:
        raise HTTPException(
            status_code=status.HTTP_422_UNPROCESSABLE_CONTENT,
            detail=str(error),
        ) from error

    settings: Settings = request.app.state.settings
    _clear_session_cookie(response, request=request, settings=settings)
    response.status_code = status.HTTP_204_NO_CONTENT
    return response


@router.post("/auth/logout", status_code=status.HTTP_204_NO_CONTENT)
def logout(
    request: Request,
    response: Response,
    actor: CurrentActor,
    _csrf: Annotated[None, Depends(require_csrf)],
    db: DbSession,
) -> Response:
    use_case = Logout(
        sessions=SqlAlchemySessionRepository(db),
        clock=SystemClock(),
    )
    use_case.execute(actor)

    settings: Settings = request.app.state.settings
    _clear_session_cookie(response, request=request, settings=settings)
    response.status_code = status.HTTP_204_NO_CONTENT
    return response

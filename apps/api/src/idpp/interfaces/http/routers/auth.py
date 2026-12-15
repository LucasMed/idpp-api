from __future__ import annotations

import secrets
from datetime import UTC, datetime, timedelta
from typing import Annotated

from fastapi import APIRouter, Depends, Header, HTTPException, Request, Response, status
from sqlalchemy import select, update

from idpp.audit import append_audit_event
from idpp.auth import (
    CurrentActor,
    login_csrf_is_valid,
    new_session_record,
    permissions_for_actor,
    permissions_for_role,
    require_csrf,
)
from idpp.config import Settings
from idpp.db import DbSession
from idpp.interfaces.http.presenters import _authenticated_user
from idpp.models import AuthSession, User
from idpp.schemas import LoginInput, PasswordChangeInput
from idpp.security import (
    csrf_token_for_login,
    csrf_token_for_session,
    dummy_password_hash,
    hash_password,
    hash_session_token,
    new_session_token,
    verify_password,
)
from idpp.users import normalize_username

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

    try:
        _, username_normalized = normalize_username(payload.username)
    except ValueError:
        username_normalized = ""
    user = db.scalar(select(User).where(User.username_normalized == username_normalized))
    valid_password = verify_password(
        user.password_hash if user is not None else dummy_password_hash(),
        payload.password,
    )
    if user is None or not user.is_active or not valid_password:
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED,
            detail="Invalid username or password.",
        )

    raw_token = new_session_token()
    new_session_record(
        db,
        user,
        hash_session_token(raw_token),
        settings.session_ttl_seconds,
    )
    response.set_cookie(
        key=settings.session_cookie_name,
        value=raw_token,
        max_age=settings.session_ttl_seconds,
        expires=datetime.now(UTC) + timedelta(seconds=settings.session_ttl_seconds),
        path="/",
        secure=request.url.scheme == "https",
        httponly=True,
        samesite=settings.cookie_samesite,
    )
    response.delete_cookie(
        key=settings.login_nonce_cookie_name,
        path="/",
        secure=request.url.scheme == "https",
        httponly=True,
        samesite="strict",
    )
    return {
        "user": _authenticated_user(user, permissions_for_role(db, user.role)),
        "csrf_token": csrf_token_for_session(raw_token, settings.csrf_secret.get_secret_value()),
    }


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
    user = db.get(User, actor.user_id)
    return _authenticated_user(
        user if user is not None else actor,
        permissions_for_actor(db, actor),
    )


@router.post("/auth/change-password")
def change_password(
    payload: PasswordChangeInput,
    request: Request,
    response: Response,
    actor: CurrentActor,
    _csrf: Annotated[None, Depends(require_csrf)],
    db: DbSession,
) -> Response:
    user = db.get(User, actor.user_id)
    if user is None or not verify_password(user.password_hash, payload.current_password):
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED,
            detail="The current password is incorrect.",
        )
    try:
        user.password_hash = hash_password(payload.new_password)
    except ValueError as error:
        raise HTTPException(
            status_code=status.HTTP_422_UNPROCESSABLE_CONTENT,
            detail=str(error),
        ) from error
    user.must_change_password = False
    now = datetime.now(UTC)
    db.execute(
        update(AuthSession)
        .where(
            AuthSession.user_id == user.id,
            AuthSession.revoked_at.is_(None),
        )
        .values(revoked_at=now)
    )
    append_audit_event(
        db,
        actor=actor,
        event_type="user_password_changed",
        target_type="user",
        target_id=user.id,
        details={"must_change_password": False},
    )
    db.flush()
    settings: Settings = request.app.state.settings
    response.delete_cookie(
        key=settings.session_cookie_name,
        path="/",
        secure=request.url.scheme == "https",
        httponly=True,
        samesite=settings.cookie_samesite,
    )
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
    auth_session = db.get(AuthSession, actor.session_id)
    if auth_session is not None and auth_session.revoked_at is None:
        auth_session.revoked_at = datetime.now(UTC)

    settings: Settings = request.app.state.settings
    response.delete_cookie(
        key=settings.session_cookie_name,
        path="/",
        secure=request.url.scheme == "https",
        httponly=True,
        samesite=settings.cookie_samesite,
    )
    response.status_code = status.HTTP_204_NO_CONTENT
    return response

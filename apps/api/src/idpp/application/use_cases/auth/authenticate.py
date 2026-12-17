"""Resolve and validate an authenticated actor from a raw session token."""

from __future__ import annotations

from idpp.application.actors import AuthenticatedActor
from idpp.application.ports import (
    Clock,
    DeviceSessionRepository,
    SessionRepository,
    TokenService,
    UserRepository,
)

from .errors import PasswordChangeRequired, Unauthenticated

PASSWORD_CHANGE_ALLOWED_PATHS = frozenset(
    {"/auth/csrf", "/auth/me", "/auth/change-password", "/auth/logout"}
)
DEVICE_PASSWORD_CHANGE_ALLOWED_PATHS = frozenset(
    {"/auth/me", "/auth/change-password", "/auth/device/logout", "/auth/device/refresh"}
)


class AuthenticateSession:
    def __init__(
        self,
        *,
        sessions: SessionRepository,
        users: UserRepository,
        tokens: TokenService,
        clock: Clock,
    ) -> None:
        self._sessions = sessions
        self._users = users
        self._tokens = tokens
        self._clock = clock

    def execute(self, *, raw_token: str | None, request_path: str) -> AuthenticatedActor:
        if not raw_token:
            raise Unauthenticated

        session = self._sessions.find_by_token_hash(self._tokens.hash_session_token(raw_token))
        now = self._clock.now()
        if session is None or session.revoked_at is not None or session.expires_at <= now:
            raise Unauthenticated

        user = self._users.get_by_id(session.user_id)
        if user is None or not user.is_active:
            raise Unauthenticated
        if user.must_change_password and request_path not in PASSWORD_CHANGE_ALLOWED_PATHS:
            raise PasswordChangeRequired

        return AuthenticatedActor(
            user_id=user.id,
            username=user.username,
            role=user.role,
            session_id=session.id,
            session_token=raw_token,
        )


class AuthenticateDeviceSession:
    def __init__(
        self,
        *,
        sessions: DeviceSessionRepository,
        users: UserRepository,
        tokens: TokenService,
        clock: Clock,
    ) -> None:
        self._sessions = sessions
        self._users = users
        self._tokens = tokens
        self._clock = clock

    def execute(self, *, raw_token: str | None, request_path: str) -> AuthenticatedActor:
        if not raw_token:
            raise Unauthenticated

        session = self._sessions.find_session_by_access_token_hash(
            self._tokens.hash_session_token(raw_token)
        )
        now = self._clock.now()
        if session is None or session.revoked_at is not None or session.expires_at <= now:
            raise Unauthenticated

        user = self._users.get_by_id(session.user_id)
        if user is None or not user.is_active:
            raise Unauthenticated
        if user.must_change_password and request_path not in DEVICE_PASSWORD_CHANGE_ALLOWED_PATHS:
            raise PasswordChangeRequired

        return AuthenticatedActor(
            user_id=user.id,
            username=user.username,
            role=user.role,
            session_id=session.id,
            session_token=raw_token,
            auth_method="bearer",
        )

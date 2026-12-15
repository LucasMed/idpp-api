"""Log in with a normalized username and password."""

from __future__ import annotations

from datetime import timedelta

from idpp.application.ports import (
    Clock,
    PasswordHasher,
    PermissionRepository,
    SessionRepository,
    TokenService,
    UserRepository,
)
from idpp.domain.identity import normalize_username

from .errors import InvalidCredentials
from .results import AuthenticatedUserView, LoginResult


class Login:
    def __init__(
        self,
        *,
        users: UserRepository,
        sessions: SessionRepository,
        permissions: PermissionRepository,
        hasher: PasswordHasher,
        tokens: TokenService,
        clock: Clock,
    ) -> None:
        self._users = users
        self._sessions = sessions
        self._permissions = permissions
        self._hasher = hasher
        self._tokens = tokens
        self._clock = clock

    def execute(self, *, username: str, password: str, session_ttl: timedelta) -> LoginResult:
        try:
            _, username_normalized = normalize_username(username)
        except ValueError:
            username_normalized = ""

        user = self._users.find_by_username_normalized(username_normalized)
        password_hash = user.password_hash if user is not None else self._hasher.dummy_hash()
        password_valid = self._hasher.verify(password_hash, password)
        if user is None or not user.is_active or not password_valid:
            raise InvalidCredentials

        raw_token = self._tokens.new_session_token()
        expires_at = self._clock.now() + session_ttl
        self._sessions.create(
            user_id=user.id,
            token_hash=self._tokens.hash_session_token(raw_token),
            expires_at=expires_at,
        )
        permissions = self._permissions.permissions_for_role(user.role)
        return LoginResult(
            user=AuthenticatedUserView(
                id=user.id,
                username=user.username,
                role=user.role,
                is_active=user.is_active,
                must_change_password=user.must_change_password,
                permissions=permissions,
            ),
            session_token=raw_token,
            expires_at=expires_at,
        )

"""Device bearer session use cases: login, refresh rotation, and logout."""

from __future__ import annotations

from datetime import timedelta
from uuid import UUID

from idpp.application.actors import AuthenticatedActor, SystemActor
from idpp.application.ports import (
    AuditLog,
    Clock,
    DeviceSessionRepository,
    LoginThrottleRepository,
    PasswordHasher,
    PermissionRepository,
    TokenService,
    UserRecord,
    UserRepository,
)
from idpp.domain.identity import normalize_username

from .errors import (
    InvalidCredentials,
    InvalidRefreshToken,
    LoginThrottled,
    RefreshTokenReuseDetected,
)
from .results import AuthenticatedUserView, DeviceTokenResult


def _device_actor(user: UserRecord, session_id: UUID) -> AuthenticatedActor:
    return AuthenticatedActor(
        user_id=user.id,
        username=user.username,
        role=user.role,
        session_id=session_id,
        session_token="",
        auth_method="bearer",
    )


def _throttle_key(username: str, normalized: str) -> str:
    key = normalized or username.replace("\x00", "").strip().casefold()
    return key[:120] or "-"


class DeviceLogin:
    def __init__(
        self,
        *,
        users: UserRepository,
        sessions: DeviceSessionRepository,
        throttles: LoginThrottleRepository,
        permissions: PermissionRepository,
        hasher: PasswordHasher,
        tokens: TokenService,
        audit: AuditLog,
        clock: Clock,
    ) -> None:
        self._users = users
        self._sessions = sessions
        self._throttles = throttles
        self._permissions = permissions
        self._hasher = hasher
        self._tokens = tokens
        self._audit = audit
        self._clock = clock

    def execute(
        self,
        *,
        username: str,
        password: str,
        access_ttl: timedelta,
        refresh_ttl: timedelta,
        throttle_limit: int,
        throttle_window: timedelta,
    ) -> DeviceTokenResult:
        try:
            _, username_normalized = normalize_username(username)
        except ValueError:
            username_normalized = ""

        throttle_key = _throttle_key(username, username_normalized)
        now = self._clock.now()
        retry_after = self._throttles.retry_after_seconds(
            throttle_key,
            now=now,
            window=throttle_window,
            max_attempts=throttle_limit,
        )
        if retry_after is not None:
            raise LoginThrottled(retry_after)

        user = (
            self._users.find_by_username_normalized(username_normalized)
            if username_normalized
            else None
        )
        password_hash = user.password_hash if user is not None else self._hasher.dummy_hash()
        password_valid = self._hasher.verify(password_hash, password)
        if user is None or not user.is_active or not password_valid:
            self._throttles.record_failure(throttle_key, now=now, window=throttle_window)
            raise InvalidCredentials

        access_token = self._tokens.new_session_token()
        refresh_token = self._tokens.new_session_token()
        access_expires_at = now + access_ttl
        refresh_expires_at = now + refresh_ttl
        session, _ = self._sessions.create_session_with_refresh_token(
            user_id=user.id,
            access_token_hash=self._tokens.hash_session_token(access_token),
            access_expires_at=access_expires_at,
            refresh_token_hash=self._tokens.hash_session_token(refresh_token),
            refresh_expires_at=refresh_expires_at,
        )
        self._throttles.clear(throttle_key)
        self._audit.record(
            actor=_device_actor(user, session.id),
            event_type="device_login",
            target_type="user",
            target_id=user.id,
            details={"family_id": str(session.id), "auth_method": "bearer"},
        )
        return DeviceTokenResult(
            user=AuthenticatedUserView(
                id=user.id,
                username=user.username,
                role=user.role,
                is_active=user.is_active,
                must_change_password=user.must_change_password,
                permissions=self._permissions.permissions_for_role(user.role),
            ),
            access_token=access_token,
            access_expires_at=access_expires_at,
            refresh_token=refresh_token,
            refresh_expires_at=refresh_expires_at,
        )


class RefreshDeviceSession:
    def __init__(
        self,
        *,
        users: UserRepository,
        sessions: DeviceSessionRepository,
        permissions: PermissionRepository,
        tokens: TokenService,
        audit: AuditLog,
        clock: Clock,
    ) -> None:
        self._users = users
        self._sessions = sessions
        self._permissions = permissions
        self._tokens = tokens
        self._audit = audit
        self._clock = clock

    def execute(
        self,
        *,
        refresh_token: str,
        access_ttl: timedelta,
        refresh_ttl: timedelta,
    ) -> DeviceTokenResult:
        now = self._clock.now()
        token_record = self._sessions.find_refresh_token_by_hash(
            self._tokens.hash_session_token(refresh_token),
            for_update=True,
        )
        if token_record is None:
            raise InvalidRefreshToken

        session = self._sessions.get_session(token_record.session_id, for_update=True)
        if session is None:
            raise InvalidRefreshToken
        user = self._users.get_by_id(session.user_id)

        if token_record.rotated_at is not None:
            self._sessions.revoke_session(session.id, now)
            audit_actor: AuthenticatedActor | SystemActor = (
                _device_actor(user, session.id) if user is not None else SystemActor("device_auth")
            )
            self._audit.record(
                actor=audit_actor,
                event_type="device_refresh_reuse_detected",
                target_type="user",
                target_id=user.id if user is not None else session.user_id,
                details={
                    "family_id": str(session.id),
                    "reason": "rotated_refresh_token_reused",
                },
            )
            raise RefreshTokenReuseDetected

        if (
            token_record.revoked_at is not None
            or token_record.expires_at <= now
            or session.revoked_at is not None
            or user is None
            or not user.is_active
        ):
            raise InvalidRefreshToken

        access_token = self._tokens.new_session_token()
        new_refresh_token = self._tokens.new_session_token()
        access_expires_at = now + access_ttl
        refresh_expires_at = now + refresh_ttl
        self._sessions.rotate_refresh_token(
            session_id=session.id,
            previous_refresh_token_id=token_record.id,
            new_access_token_hash=self._tokens.hash_session_token(access_token),
            access_expires_at=access_expires_at,
            new_refresh_token_hash=self._tokens.hash_session_token(new_refresh_token),
            refresh_expires_at=refresh_expires_at,
            rotated_at=now,
        )
        self._audit.record(
            actor=_device_actor(user, session.id),
            event_type="device_refresh",
            target_type="user",
            target_id=user.id,
            details={"family_id": str(session.id)},
        )
        return DeviceTokenResult(
            user=AuthenticatedUserView(
                id=user.id,
                username=user.username,
                role=user.role,
                is_active=user.is_active,
                must_change_password=user.must_change_password,
                permissions=self._permissions.permissions_for_role(user.role),
            ),
            access_token=access_token,
            access_expires_at=access_expires_at,
            refresh_token=new_refresh_token,
            refresh_expires_at=refresh_expires_at,
        )


class LogoutDeviceSession:
    def __init__(
        self,
        *,
        sessions: DeviceSessionRepository,
        audit: AuditLog,
        clock: Clock,
    ) -> None:
        self._sessions = sessions
        self._audit = audit
        self._clock = clock

    def execute(self, actor: AuthenticatedActor) -> None:
        now = self._clock.now()
        session = self._sessions.get_session(actor.session_id)
        if session is not None and session.revoked_at is None:
            self._sessions.revoke_session(session.id, now)
        self._audit.record(
            actor=actor,
            event_type="device_logout",
            target_type="user",
            target_id=actor.user_id,
            details={"family_id": str(actor.session_id)},
        )

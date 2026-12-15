from __future__ import annotations

import subprocess
import sys
from dataclasses import replace
from datetime import UTC, datetime, timedelta
from uuid import UUID, uuid4

import pytest

from idpp.application.actors import AuthenticatedActor
from idpp.application.ports import SessionRecord, UserRecord
from idpp.application.use_cases.auth import (
    PASSWORD_CHANGE_ALLOWED_PATHS,
    AuthenticateSession,
    ChangePassword,
    GetCurrentUser,
    InvalidCredentials,
    InvalidCurrentPassword,
    Login,
    Logout,
    PasswordChangeRequired,
    Unauthenticated,
)
from idpp.domain.enums import UserRole

NOW = datetime(2026, 1, 1, 12, 0, tzinfo=UTC)
PASSWORD = "correct horse battery staple"


class FakeClock:
    def __init__(self, now: datetime = NOW) -> None:
        self._now = now

    def now(self) -> datetime:
        return self._now


class FakePasswordHasher:
    def __init__(self) -> None:
        self.verify_calls: list[tuple[str, str]] = []
        self.hash_calls: list[str] = []

    def hash(self, password: str) -> str:
        self.hash_calls.append(password)
        if not password:
            raise ValueError("Password must contain between 1 and 1024 UTF-8 bytes.")
        return f"hashed:{password}"

    def verify(self, password_hash: str, password: str) -> bool:
        self.verify_calls.append((password_hash, password))
        return password_hash == f"hashed:{password}"

    def dummy_hash(self) -> str:
        return "dummy-hash"


class FakeTokenService:
    def __init__(self) -> None:
        self.issued: list[str] = []

    def new_session_token(self) -> str:
        token = f"token-{len(self.issued) + 1}"
        self.issued.append(token)
        return token

    def hash_session_token(self, token: str) -> str:
        return f"hash:{token}"


class FakeUserRepository:
    def __init__(self, *users: UserRecord) -> None:
        self.users: dict[UUID, UserRecord] = {user.id: user for user in users}
        self.password_updates: list[tuple[UUID, str, bool]] = []

    def find_by_username_normalized(self, username_normalized: str) -> UserRecord | None:
        return next(
            (
                user
                for user in self.users.values()
                if user.username.casefold() == username_normalized
            ),
            None,
        )

    def get_by_id(self, user_id: UUID) -> UserRecord | None:
        return self.users.get(user_id)

    def update_password(
        self,
        user_id: UUID,
        *,
        password_hash: str,
        must_change_password: bool,
    ) -> None:
        user = self.users[user_id]
        self.users[user_id] = replace(
            user,
            password_hash=password_hash,
            must_change_password=must_change_password,
        )
        self.password_updates.append((user_id, password_hash, must_change_password))


class FakeSessionRepository:
    def __init__(self) -> None:
        self.sessions: dict[UUID, SessionRecord] = {}
        self.created: list[SessionRecord] = []

    def add(self, record: SessionRecord) -> SessionRecord:
        self.sessions[record.id] = record
        return record

    def create(self, *, user_id: UUID, token_hash: str, expires_at: datetime) -> SessionRecord:
        record = SessionRecord(
            id=uuid4(),
            user_id=user_id,
            token_hash=token_hash,
            expires_at=expires_at,
            revoked_at=None,
        )
        self.sessions[record.id] = record
        self.created.append(record)
        return record

    def find_by_token_hash(self, token_hash: str) -> SessionRecord | None:
        return next(
            (session for session in self.sessions.values() if session.token_hash == token_hash),
            None,
        )

    def get(self, session_id: UUID) -> SessionRecord | None:
        return self.sessions.get(session_id)

    def revoke(self, session_id: UUID, revoked_at: datetime) -> None:
        self.sessions[session_id] = replace(self.sessions[session_id], revoked_at=revoked_at)

    def revoke_all_for_user(self, user_id: UUID, revoked_at: datetime) -> None:
        for session_id, session in list(self.sessions.items()):
            if session.user_id == user_id and session.revoked_at is None:
                self.sessions[session_id] = replace(session, revoked_at=revoked_at)


class FakePermissionRepository:
    def __init__(self, permissions: dict[str, frozenset[str]] | None = None) -> None:
        self._permissions = permissions or {}

    def permissions_for_role(self, role: UserRole | str) -> frozenset[str]:
        key = role.value if isinstance(role, UserRole) else role
        return self._permissions.get(key, frozenset())


class FakeAuditLog:
    def __init__(self) -> None:
        self.events: list[dict[str, object]] = []

    def record(
        self,
        *,
        actor: AuthenticatedActor,
        event_type: str,
        target_type: str,
        target_id: UUID,
        details: dict[str, object],
    ) -> None:
        self.events.append(
            {
                "actor": actor,
                "event_type": event_type,
                "target_type": target_type,
                "target_id": target_id,
                "details": details,
            }
        )


def _user_record(
    *,
    username: str = "alice",
    role: UserRole | str = UserRole.REVIEWER,
    is_active: bool = True,
    must_change_password: bool = False,
    password: str = PASSWORD,
) -> UserRecord:
    return UserRecord(
        id=uuid4(),
        username=username,
        role=role,
        is_active=is_active,
        must_change_password=must_change_password,
        password_hash=f"hashed:{password}",
    )


def _session(user: UserRecord, token: str = "raw-token") -> SessionRecord:
    return SessionRecord(
        id=uuid4(),
        user_id=user.id,
        token_hash=f"hash:{token}",
        expires_at=NOW + timedelta(hours=1),
        revoked_at=None,
    )


def _actor(
    user: UserRecord,
    *,
    session_id: UUID | None = None,
    token: str = "raw-token",
) -> AuthenticatedActor:
    return AuthenticatedActor(
        user_id=user.id,
        username=user.username,
        role=user.role,
        session_id=session_id or uuid4(),
        session_token=token,
    )


def test_login_creates_session_and_returns_authenticated_user() -> None:
    user = _user_record(username="alice", password="s3cret")
    sessions = FakeSessionRepository()
    hasher = FakePasswordHasher()
    tokens = FakeTokenService()
    permissions = FakePermissionRepository(
        {"reviewer": frozenset({"documents:upload", "review_cases:read"})}
    )
    use_case = Login(
        users=FakeUserRepository(user),
        sessions=sessions,
        permissions=permissions,
        hasher=hasher,
        tokens=tokens,
        clock=FakeClock(),
    )

    result = use_case.execute(
        username="  Alice  ",
        password="s3cret",
        session_ttl=timedelta(seconds=600),
    )

    assert result.session_token == "token-1"
    assert result.expires_at == NOW + timedelta(seconds=600)
    assert result.user.id == user.id
    assert result.user.username == "alice"
    assert result.user.role == UserRole.REVIEWER
    assert result.user.is_active is True
    assert result.user.must_change_password is False
    assert result.user.permissions == frozenset({"documents:upload", "review_cases:read"})
    assert len(sessions.created) == 1
    created = sessions.created[0]
    assert created.user_id == user.id
    assert created.token_hash == "hash:token-1"
    assert created.expires_at == NOW + timedelta(seconds=600)
    assert hasher.verify_calls == [("hashed:s3cret", "s3cret")]


def test_login_rejects_unknown_user_with_dummy_hash() -> None:
    hasher = FakePasswordHasher()
    sessions = FakeSessionRepository()
    use_case = Login(
        users=FakeUserRepository(),
        sessions=sessions,
        permissions=FakePermissionRepository(),
        hasher=hasher,
        tokens=FakeTokenService(),
        clock=FakeClock(),
    )

    with pytest.raises(InvalidCredentials):
        use_case.execute(
            username="missing",
            password="whatever",
            session_ttl=timedelta(seconds=600),
        )

    assert hasher.verify_calls == [("dummy-hash", "whatever")]
    assert sessions.created == []


def test_login_rejects_wrong_password_inactive_user_and_invalid_username() -> None:
    active = _user_record(username="active", password="right")
    inactive = _user_record(username="inactive", is_active=False, password="right")
    sessions = FakeSessionRepository()

    def login(username: str, password: str) -> Login:
        return Login(
            users=FakeUserRepository(active, inactive),
            sessions=sessions,
            permissions=FakePermissionRepository(),
            hasher=FakePasswordHasher(),
            tokens=FakeTokenService(),
            clock=FakeClock(),
        )

    with pytest.raises(InvalidCredentials):
        login("active", "wrong").execute(
            username="active",
            password="wrong",
            session_ttl=timedelta(seconds=600),
        )
    with pytest.raises(InvalidCredentials):
        login("inactive", "right").execute(
            username="inactive",
            password="right",
            session_ttl=timedelta(seconds=600),
        )
    with pytest.raises(InvalidCredentials):
        login("", "right").execute(
            username="\x00",
            password="right",
            session_ttl=timedelta(seconds=600),
        )
    assert sessions.created == []


def test_change_password_updates_hash_revokes_sessions_and_records_audit() -> None:
    user = _user_record(password="current-password")
    other_user = _user_record(username="bob", role=UserRole.ADMIN, password="other-password")
    users = FakeUserRepository(user, other_user)
    sessions = FakeSessionRepository()
    first = sessions.add(_session(user, token="first"))
    second = sessions.add(_session(user, token="second"))
    other_session = sessions.add(_session(other_user, token="other"))
    hasher = FakePasswordHasher()
    audit = FakeAuditLog()
    actor = _actor(user, session_id=first.id, token="first")

    ChangePassword(
        users=users,
        sessions=sessions,
        hasher=hasher,
        audit=audit,
        clock=FakeClock(),
    ).execute(
        actor,
        current_password="current-password",
        new_password="new-password",
    )

    assert users.users[user.id].password_hash == "hashed:new-password"
    assert users.users[user.id].must_change_password is False
    assert users.password_updates == [(user.id, "hashed:new-password", False)]
    assert sessions.sessions[first.id].revoked_at == NOW
    assert sessions.sessions[second.id].revoked_at == NOW
    assert sessions.sessions[other_session.id].revoked_at is None
    assert hasher.hash_calls == ["new-password"]
    assert len(audit.events) == 1
    event = audit.events[0]
    assert event["actor"] is actor
    assert event["event_type"] == "user_password_changed"
    assert event["target_type"] == "user"
    assert event["target_id"] == user.id
    assert event["details"] == {"must_change_password": False}


def test_change_password_rejects_wrong_current_password_before_mutation() -> None:
    user = _user_record(password="right")
    users = FakeUserRepository(user)
    sessions = FakeSessionRepository()
    first = sessions.add(_session(user))
    hasher = FakePasswordHasher()
    audit = FakeAuditLog()

    with pytest.raises(InvalidCurrentPassword):
        ChangePassword(
            users=users,
            sessions=sessions,
            hasher=hasher,
            audit=audit,
            clock=FakeClock(),
        ).execute(
            _actor(user, session_id=first.id),
            current_password="wrong",
            new_password="new-password",
        )

    assert users.password_updates == []
    assert hasher.hash_calls == []
    assert audit.events == []
    assert sessions.sessions[first.id].revoked_at is None


def test_change_password_propagates_password_policy_error_before_mutation() -> None:
    user = _user_record(password="right")
    users = FakeUserRepository(user)
    sessions = FakeSessionRepository()
    first = sessions.add(_session(user))
    audit = FakeAuditLog()

    with pytest.raises(ValueError):
        ChangePassword(
            users=users,
            sessions=sessions,
            hasher=FakePasswordHasher(),
            audit=audit,
            clock=FakeClock(),
        ).execute(
            _actor(user, session_id=first.id),
            current_password="right",
            new_password="",
        )

    assert users.password_updates == []
    assert audit.events == []
    assert sessions.sessions[first.id].revoked_at is None


def test_forced_password_change_blocks_non_allowed_paths() -> None:
    user = _user_record(must_change_password=True)
    session = _session(user)
    sessions = FakeSessionRepository()
    sessions.add(session)
    use_case = AuthenticateSession(
        sessions=sessions,
        users=FakeUserRepository(user),
        tokens=FakeTokenService(),
        clock=FakeClock(),
    )

    assert set(PASSWORD_CHANGE_ALLOWED_PATHS) == {
        "/auth/csrf",
        "/auth/me",
        "/auth/change-password",
        "/auth/logout",
    }
    for path in sorted(PASSWORD_CHANGE_ALLOWED_PATHS):
        actor = use_case.execute(raw_token="raw-token", request_path=path)
        assert actor.user_id == user.id
        assert actor.session_id == session.id
        assert actor.session_token == "raw-token"

    with pytest.raises(PasswordChangeRequired):
        use_case.execute(raw_token="raw-token", request_path="/intake-attempts")


def test_authenticate_rejects_missing_unknown_revoked_expired_and_inactive() -> None:
    active = _user_record(username="active")
    inactive = _user_record(username="inactive", is_active=False)
    sessions = FakeSessionRepository()
    active_session = sessions.add(_session(active, token="active"))
    sessions.add(_session(inactive, token="inactive"))
    sessions.add(replace(_session(active, token="revoked"), revoked_at=NOW))
    sessions.add(
        replace(
            _session(active, token="expired"),
            expires_at=NOW,
        )
    )
    users = FakeUserRepository(active, inactive)

    def authenticate(raw_token: str | None) -> AuthenticatedActor:
        return AuthenticateSession(
            sessions=sessions,
            users=users,
            tokens=FakeTokenService(),
            clock=FakeClock(),
        ).execute(raw_token=raw_token, request_path="/auth/me")

    with pytest.raises(Unauthenticated):
        authenticate(None)
    with pytest.raises(Unauthenticated):
        authenticate("unknown")
    with pytest.raises(Unauthenticated):
        authenticate("revoked")
    with pytest.raises(Unauthenticated):
        authenticate("expired")
    with pytest.raises(Unauthenticated):
        authenticate("inactive")

    actor = authenticate("active")
    assert actor.user_id == active.id
    assert actor.session_id == active_session.id


def test_logout_revokes_only_the_actor_session() -> None:
    user = _user_record()
    sessions = FakeSessionRepository()
    current = sessions.add(_session(user, token="current"))
    other = sessions.add(_session(user, token="other"))
    actor = _actor(user, session_id=current.id, token="current")

    Logout(sessions=sessions, clock=FakeClock()).execute(actor)

    assert sessions.sessions[current.id].revoked_at == NOW
    assert sessions.sessions[other.id].revoked_at is None

    later = FakeClock(now=NOW + timedelta(minutes=5))
    Logout(sessions=sessions, clock=later).execute(actor)
    assert sessions.sessions[current.id].revoked_at == NOW


def test_get_current_user_returns_user_state_and_permissions() -> None:
    user = _user_record(
        username="alice",
        role=UserRole.REVIEWER,
        must_change_password=True,
    )
    permissions = FakePermissionRepository({"reviewer": frozenset({"review_cases:read"})})

    view = GetCurrentUser(
        users=FakeUserRepository(user),
        permissions=permissions,
    ).execute(_actor(user))

    assert view.id == user.id
    assert view.username == "alice"
    assert view.role == UserRole.REVIEWER
    assert view.is_active is True
    assert view.must_change_password is True
    assert view.permissions == frozenset({"review_cases:read"})


def test_get_current_user_falls_back_to_actor_when_user_is_missing() -> None:
    actor = AuthenticatedActor(
        user_id=uuid4(),
        username="ghost",
        role=UserRole.ADMIN,
        session_id=uuid4(),
        session_token="raw-token",
    )
    permissions = FakePermissionRepository({"admin": frozenset({"roles:manage"})})

    view = GetCurrentUser(
        users=FakeUserRepository(),
        permissions=permissions,
    ).execute(actor)

    assert view.id == actor.user_id
    assert view.username == "ghost"
    assert view.role == UserRole.ADMIN
    assert view.is_active is True
    assert view.must_change_password is False
    assert view.permissions == frozenset({"roles:manage"})


def test_auth_use_cases_import_without_framework_or_persistence() -> None:
    script = (
        "import sys\n"
        "import idpp.application.use_cases.auth\n"
        "forbidden = {'sqlalchemy', 'fastapi'}\n"
        "loaded = sorted(forbidden & {name.split('.')[0] for name in sys.modules})\n"
        "assert not loaded, loaded\n"
    )
    result = subprocess.run(
        [sys.executable, "-c", script],
        capture_output=True,
        text=True,
        check=False,
    )
    assert result.returncode == 0, result.stderr

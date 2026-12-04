from __future__ import annotations

import json
from concurrent.futures import ThreadPoolExecutor
from datetime import UTC, datetime, timedelta
from hashlib import sha256
from threading import Barrier
from uuid import uuid4

import pytest
from sqlalchemy import func, inspect, select, text
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session
from starlette.testclient import TestClient

from idpp.app import create_app
from idpp.config import Settings
from idpp.models import (
    USERNAME_UNIQUE_CONSTRAINT,
    AuditEvent,
    AuthSession,
    User,
    UserRole,
)
from tests.conftest import EmptyInvoiceExtractor, create_test_user, csrf_headers, login

PASSWORD = "correct horse battery staple"
CSRF_SECRET = "test-only-csrf-secret-with-sufficient-length"


def _client(engine) -> TestClient:
    settings = Settings(database_url="unused-by-injected-engine", csrf_secret=CSRF_SECRET)
    return TestClient(
        create_app(
            settings=settings,
            engine=engine,
            invoice_extractor=EmptyInvoiceExtractor(),
        ),
        base_url="https://testserver",
    )


def test_forged_and_expired_session_tokens_are_rejected(client: TestClient, engine) -> None:
    client.cookies.set("idpp_session", "forged-token", domain="testserver", path="/")
    assert client.get("/auth/me").status_code == 401
    client.cookies.clear()

    expired_token = "expired-session-token"
    with Session(engine) as session, session.begin():
        user = User(
            username="expired-user",
            username_normalized="expired-user",
            password_hash="unused",
            role=UserRole.REVIEWER,
            is_active=True,
        )
        session.add(user)
        session.flush()
        session.add(
            AuthSession(
                user_id=user.id,
                token_hash=sha256(expired_token.encode()).hexdigest(),
                expires_at=datetime.now(UTC) - timedelta(seconds=1),
            )
        )
    client.cookies.set("idpp_session", expired_token, domain="testserver", path="/")
    assert client.get("/auth/me").status_code == 401


def test_login_rejects_missing_and_invalid_csrf_tokens(client: TestClient, engine) -> None:
    create_test_user(engine, "login-admin", role=UserRole.ADMIN)
    payload = {"username": "login-admin", "password": PASSWORD}
    assert client.post("/auth/login", json=payload).status_code == 403

    csrf_response = client.get("/auth/login-csrf")
    invalid = client.post(
        "/auth/login",
        json=payload,
        headers={"X-CSRF-Token": csrf_response.json()["csrf_token"] + "x"},
    )
    assert invalid.status_code == 403
    with Session(engine) as session:
        assert session.scalar(select(func.count()).select_from(AuthSession)) == 0


def test_non_ascii_csrf_headers_fail_closed(client: TestClient, engine, admin_user: User) -> None:
    lenient = TestClient(
        client.app,
        base_url="https://testserver",
        raise_server_exceptions=False,
    )
    login(lenient, "admin")
    response = lenient.post(
        "/admin/users",
        json={
            "username": "nonascii-csrf",
            "password": "another sufficiently long passphrase",
            "role": "reviewer",
        },
        headers={"X-CSRF-Token": b"\xe9"},
    )
    assert response.status_code == 403

    pre_auth = TestClient(
        client.app,
        base_url="https://testserver",
        raise_server_exceptions=False,
    )
    pre_auth.get("/auth/login-csrf")
    response = pre_auth.post(
        "/auth/login",
        json={"username": "admin", "password": PASSWORD},
        headers={"X-CSRF-Token": b"\xe9"},
    )
    assert response.status_code == 403
    with Session(engine) as session:
        assert session.scalar(select(func.count()).select_from(AuthSession)) == 1
    lenient.close()
    pre_auth.close()


def test_nul_username_is_rejected_without_database_error(
    client: TestClient, engine, admin_user: User
) -> None:
    lenient = TestClient(
        client.app,
        base_url="https://testserver",
        raise_server_exceptions=False,
    )
    nonce = lenient.get("/auth/login-csrf").json()["csrf_token"]
    login_response = lenient.post(
        "/auth/login",
        json={"username": "\x00", "password": PASSWORD},
        headers={"X-CSRF-Token": nonce},
    )
    assert login_response.status_code == 401

    login(lenient, "admin")
    response = lenient.post(
        "/admin/users",
        json={
            "username": "\x00",
            "password": "another sufficiently long passphrase",
            "role": "reviewer",
        },
        headers=csrf_headers(lenient),
    )
    assert response.status_code == 422
    with Session(engine) as session:
        assert session.scalar(select(func.count()).select_from(User)) == 1
    lenient.close()


def test_csrf_token_is_bound_to_the_authenticated_session(engine) -> None:
    create_test_user(engine, "admin-a", role=UserRole.ADMIN)
    create_test_user(engine, "admin-b", role=UserRole.ADMIN)
    first, second = _client(engine), _client(engine)
    login(first, "admin-a")
    login(second, "admin-b")
    first_csrf = csrf_headers(first)["X-CSRF-Token"]

    response = second.post(
        "/admin/users",
        json={
            "username": "cross-session",
            "password": "another sufficiently long passphrase",
            "role": "reviewer",
        },
        headers={"X-CSRF-Token": first_csrf},
    )

    assert response.status_code == 403
    with Session(engine) as session:
        assert (
            session.scalar(
                select(func.count())
                .select_from(User)
                .where(User.username_normalized == "cross-session")
            )
            == 0
        )
    first.close()
    second.close()


def test_role_change_applies_to_existing_session(engine, admin_user: User) -> None:
    reviewer_admin = create_test_user(engine, "reviewer-admin", role=UserRole.ADMIN)
    administrator, subject = _client(engine), _client(engine)
    login(administrator, "admin")
    login(subject, "reviewer-admin")
    assert subject.get("/admin/users").status_code == 200

    response = administrator.patch(
        f"/admin/users/{reviewer_admin.id}",
        json={"role": "reviewer"},
        headers=csrf_headers(administrator),
    )

    assert response.status_code == 200
    assert subject.get("/admin/users").status_code == 403
    assert subject.get("/auth/me").json()["role"] == "reviewer"
    administrator.close()
    subject.close()


def test_three_concurrent_admin_demotions_preserve_one_active_admin(engine) -> None:
    admins = [
        create_test_user(engine, f"parallel-admin-{index}", role=UserRole.ADMIN)
        for index in range(3)
    ]
    clients = [_client(engine) for _ in admins]
    for client, admin in zip(clients, admins, strict=True):
        login(client, admin.username)
    headers = [csrf_headers(client) for client in clients]
    barrier = Barrier(3)

    def demote(client: TestClient, user_id, csrf_header: dict[str, str]) -> int:
        barrier.wait()
        return client.patch(
            f"/admin/users/{user_id}",
            json={"role": "reviewer"},
            headers=csrf_header,
        ).status_code

    with ThreadPoolExecutor(max_workers=3) as executor:
        results = list(
            executor.map(
                lambda args: demote(*args),
                list(zip(clients, [admin.id for admin in admins], headers, strict=True)),
            )
        )

    assert sorted(results) == [200, 200, 409]
    with Session(engine) as session:
        count = session.scalar(
            select(func.count())
            .select_from(User)
            .where(
                User.role == UserRole.ADMIN,
                User.is_active.is_(True),
            )
        )
        role_events = session.scalar(
            select(func.count())
            .select_from(AuditEvent)
            .where(AuditEvent.event_type == "user_role_changed")
        )
    assert count == 1
    assert role_events == 2
    for client in clients:
        client.close()


def test_migration_creates_auth_constraints_and_indexes(engine) -> None:
    inspector = inspect(engine)
    assert {"users", "auth_sessions", "audit_events"} <= set(inspector.get_table_names())
    assert USERNAME_UNIQUE_CONSTRAINT in {
        constraint["name"] for constraint in inspector.get_unique_constraints("users")
    }
    assert "ck_audit_events_actor_identity" in {
        constraint["name"] for constraint in inspector.get_check_constraints("audit_events")
    }
    assert "ix_auth_sessions_user_active" in {
        index["name"] for index in inspector.get_indexes("auth_sessions")
    }
    user = create_test_user(engine, "constraint-target")
    with Session(engine) as session:
        with pytest.raises(IntegrityError):
            with session.begin_nested():
                session.execute(
                    text(
                        "INSERT INTO audit_events "
                        "(id, actor_type, actor_user_id, actor_system, event_type, "
                        "target_type, target_id, details) "
                        "VALUES (:id, 'human', :user_id, 'both-set', 'probe', 'user', :id, '{}')"
                    ),
                    {"id": uuid4(), "user_id": user.id},
                )


def test_rejected_account_mutations_leave_state_unchanged(
    client: TestClient, engine, admin_user: User
) -> None:
    create_test_user(engine, "existing-user")
    login(client, "admin")
    headers = csrf_headers(client)

    def snapshot() -> tuple[list[tuple], list[tuple], list[tuple]]:
        with Session(engine) as session:
            users = sorted(
                (
                    str(user.id),
                    user.username,
                    user.username_normalized,
                    user.role.value,
                    user.is_active,
                    user.password_hash,
                )
                for user in session.scalars(select(User))
            )
            events = sorted(
                (
                    str(event.id),
                    event.actor_type.value,
                    str(event.actor_user_id),
                    event.event_type,
                    event.target_type,
                    str(event.target_id),
                    json.dumps(event.details, sort_keys=True),
                )
                for event in session.scalars(select(AuditEvent))
            )
            sessions = sorted(
                (
                    str(auth_session.id),
                    str(auth_session.user_id),
                    auth_session.token_hash,
                    auth_session.revoked_at.isoformat() if auth_session.revoked_at else None,
                    auth_session.expires_at.isoformat(),
                )
                for auth_session in session.scalars(select(AuthSession))
            )
        return users, events, sessions

    before = snapshot()
    assert (
        client.post(
            "/admin/users",
            json={
                "username": "existing-user",
                "password": "another sufficiently long passphrase",
                "role": "reviewer",
            },
            headers=headers,
        ).status_code
        == 409
    )
    assert (
        client.post(
            "/admin/users",
            json={"username": "invalid-role", "password": "p", "role": "owner"},
            headers=headers,
        ).status_code
        == 422
    )
    assert (
        client.patch(f"/admin/users/{admin_user.id}", json={}, headers=headers).status_code == 422
    )
    assert (
        client.patch(
            f"/admin/users/{uuid4()}",
            json={"is_active": False},
            headers=headers,
        ).status_code
        == 404
    )
    assert (
        client.patch(
            f"/admin/users/{admin_user.id}",
            json={"is_active": False},
            headers=headers,
        ).status_code
        == 409
    )
    assert (
        client.post(
            "/admin/users",
            json={
                "username": "missing-csrf",
                "password": "another sufficiently long passphrase",
                "role": "reviewer",
            },
        ).status_code
        == 403
    )
    assert client.post("/auth/logout").status_code == 403
    assert snapshot() == before


def test_concurrent_duplicate_username_creates_one_user_and_one_audit_event(
    engine,
) -> None:
    admins = [
        create_test_user(engine, f"account-admin-{index}", role=UserRole.ADMIN)
        for index in range(4)
    ]
    clients = [_client(engine) for _ in admins]
    for client, admin in zip(clients, admins, strict=True):
        login(client, admin.username)
    headers = [csrf_headers(client) for client in clients]
    barrier = Barrier(4)
    payload = {
        "username": "concurrent-reviewer",
        "password": "another sufficiently long passphrase",
        "role": "reviewer",
    }

    def create_account(client: TestClient, csrf_header: dict[str, str]) -> int:
        barrier.wait()
        return client.post("/admin/users", json=payload, headers=csrf_header).status_code

    with ThreadPoolExecutor(max_workers=4) as executor:
        statuses = list(
            executor.map(
                lambda args: create_account(*args),
                list(zip(clients, headers, strict=True)),
            )
        )

    assert sorted(statuses) == [201, 409, 409, 409]
    with Session(engine) as session:
        assert (
            session.scalar(
                select(func.count())
                .select_from(User)
                .where(User.username_normalized == "concurrent-reviewer")
            )
            == 1
        )
        assert (
            session.scalar(
                select(func.count())
                .select_from(AuditEvent)
                .where(AuditEvent.event_type == "user_created")
            )
            == 1
        )
    for client in clients:
        client.close()

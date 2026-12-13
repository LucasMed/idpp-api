from __future__ import annotations

import hashlib
from uuid import UUID

from sqlalchemy import select
from sqlalchemy.orm import Session
from starlette.testclient import TestClient

from idpp.models import AuditEvent, AuthSession, Permission, Role, User, UserRole
from idpp.security import hash_password
from tests.conftest import create_test_user, csrf_headers, login


def test_login_and_current_user_return_effective_role_permissions(
    client: TestClient, engine
) -> None:
    with Session(engine) as session, session.begin():
        read_all = session.get(Permission, "documents:read_all")
        assert read_all is not None
        role = Role(code="limited_viewer", name="Limited Viewer")
        role.permissions.append(read_all)
        session.add(role)
        session.add(
            User(
                username="limited-viewer",
                username_normalized="limited-viewer",
                password_hash=hash_password("correct horse battery staple"),
                role=role.code,
                is_active=True,
            )
        )

    csrf_response = client.get("/auth/login-csrf")
    login_response = client.post(
        "/auth/login",
        json={"username": "limited-viewer", "password": "correct horse battery staple"},
        headers={"X-CSRF-Token": csrf_response.json()["csrf_token"]},
    )
    current_user_response = client.get("/auth/me")

    assert login_response.status_code == 200
    assert login_response.json()["user"]["permissions"] == ["documents:read_all"]
    assert current_user_response.status_code == 200
    assert current_user_response.json()["permissions"] == ["documents:read_all"]

    with Session(engine) as session, session.begin():
        role = session.get(Role, "limited_viewer")
        assert role is not None
        role.is_active = False

    inactive_role_response = client.get("/auth/me")
    assert inactive_role_response.status_code == 200
    assert inactive_role_response.json()["permissions"] == []


def test_login_requires_pre_auth_csrf(client: TestClient, engine) -> None:
    create_test_user(engine, "admin", role=UserRole.ADMIN)

    response = client.post(
        "/auth/login",
        json={"username": "admin", "password": "correct horse battery staple"},
    )

    assert response.status_code == 403
    assert client.get("/auth/me").status_code == 401


def test_corrupted_password_hash_returns_generic_login_failure(client: TestClient, engine) -> None:
    user = create_test_user(engine, "broken-hash", role=UserRole.ADMIN)
    with Session(engine) as session, session.begin():
        stored_user = session.get(User, user.id)
        assert stored_user is not None
        stored_user.password_hash = "not-an-argon2-hash"

    csrf_response = client.get("/auth/login-csrf")
    response = client.post(
        "/auth/login",
        json={"username": "broken-hash", "password": "correct horse battery staple"},
        headers={"X-CSRF-Token": csrf_response.json()["csrf_token"]},
    )

    assert response.status_code == 401
    assert response.json()["detail"] == "Invalid username or password."
    assert client.cookies.get("idpp_session") is None


def test_login_uses_argon2id_and_sets_revocable_secure_cookie(
    client: TestClient, engine, admin_user: User
) -> None:
    stored_hash = admin_user.password_hash
    assert stored_hash.startswith("$argon2id$")

    login(client, "admin")

    cookie_headers = client.cookies.jar
    session_cookie = client.cookies.get("idpp_session")
    assert session_cookie
    assert any(cookie.name == "idpp_session" and cookie.secure for cookie in cookie_headers)
    assert any(
        cookie.name == "idpp_session" and cookie.has_nonstandard_attr("HttpOnly")
        for cookie in cookie_headers
    )
    assert any(
        cookie.name == "idpp_session" and cookie.get_nonstandard_attr("SameSite").lower() == "lax"
        for cookie in cookie_headers
    )

    with Session(engine) as session:
        auth_session = session.scalar(select(AuthSession))
        assert auth_session is not None
        assert auth_session.token_hash == hashlib.sha256(session_cookie.encode()).hexdigest()
        assert session_cookie not in auth_session.token_hash


def test_authenticated_actor_is_used_for_user_audit_and_client_actor_id_is_rejected(
    client: TestClient, engine, admin_user: User
) -> None:
    login(client, "admin")
    headers = csrf_headers(client)
    user_payload = {
        "username": "reviewer",
        "password": "another sufficiently long passphrase",
        "role": "reviewer",
    }

    missing_csrf = client.post("/admin/users", json=user_payload)
    assert missing_csrf.status_code == 403

    forged = client.post(
        "/admin/users",
        json={**user_payload, "actor_user_id": str(UUID(int=999))},
        headers=headers,
    )
    assert forged.status_code == 422

    response = client.post(
        "/admin/users",
        json=user_payload,
        headers={**headers, "X-Actor-Id": str(UUID(int=999))},
    )
    assert response.status_code == 201

    with Session(engine) as session:
        event = session.scalar(select(AuditEvent).where(AuditEvent.event_type == "user_created"))
        assert event is not None
        assert event.actor_type == "human"
        assert event.actor_user_id == admin_user.id
        assert str(event.target_id) == response.json()["id"]


def test_reviewer_is_denied_account_management_and_mutations_require_csrf(
    client: TestClient, engine
) -> None:
    create_test_user(engine, "reviewer", role=UserRole.REVIEWER)
    login(client, "reviewer")

    assert client.get("/admin/users").status_code == 403
    response = client.post(
        "/admin/users",
        json={
            "username": "second-reviewer",
            "password": "another sufficiently long passphrase",
            "role": "reviewer",
        },
    )
    assert response.status_code == 403


def test_disabling_user_revokes_sessions_and_records_authenticated_actor(
    client: TestClient, engine, admin_user: User
) -> None:
    reviewer = create_test_user(engine, "reviewer", role=UserRole.REVIEWER)
    reviewer_client = TestClient(client.app, base_url="https://testserver")
    login(reviewer_client, "reviewer")
    assert reviewer_client.get("/auth/me").status_code == 200

    login(client, "admin")
    response = client.patch(
        f"/admin/users/{reviewer.id}",
        json={"is_active": False},
        headers=csrf_headers(client),
    )
    assert response.status_code == 200
    assert reviewer_client.get("/auth/me").status_code == 401

    with Session(engine) as session:
        event = session.scalar(select(AuditEvent).where(AuditEvent.event_type == "user_disabled"))
        assert event is not None
        assert event.actor_user_id == admin_user.id
        auth_session = session.scalar(select(AuthSession).where(AuthSession.user_id == reviewer.id))
        assert auth_session is not None
        assert auth_session.revoked_at is not None
    reviewer_client.close()


def test_last_active_admin_cannot_be_disabled_or_demoted(
    client: TestClient, engine, admin_user: User
) -> None:
    login(client, "admin")

    demote = client.patch(
        f"/admin/users/{admin_user.id}",
        json={"role": "reviewer"},
        headers=csrf_headers(client),
    )
    disable = client.patch(
        f"/admin/users/{admin_user.id}",
        json={"is_active": False},
        headers=csrf_headers(client),
    )

    assert demote.status_code == 409
    assert disable.status_code == 409
    with Session(engine) as session:
        admin = session.get(User, admin_user.id)
        assert admin is not None
        assert admin.is_active is True
        assert admin.role == UserRole.ADMIN
        assert session.scalars(select(AuditEvent)).all() == []


def test_logout_revokes_session_and_requires_csrf(
    client: TestClient, engine, admin_user: User
) -> None:
    login(client, "admin")
    session_cookie = client.cookies.get("idpp_session")
    assert session_cookie

    rejected = client.post("/auth/logout")
    assert rejected.status_code == 403

    response = client.post("/auth/logout", headers=csrf_headers(client))
    assert response.status_code == 204
    assert client.get("/auth/me").status_code == 401

    with Session(engine) as session:
        auth_session = session.scalar(select(AuthSession))
        assert auth_session is not None
        assert auth_session.revoked_at is not None

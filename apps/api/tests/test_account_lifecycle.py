from __future__ import annotations

from sqlalchemy import select
from sqlalchemy.orm import Session
from starlette.testclient import TestClient

from idpp.models import AuditEvent, User, UserRole
from idpp.security import verify_password
from tests.conftest import create_test_user, csrf_headers, login


def test_admin_can_revoke_and_reset_password(
    client: TestClient,
    engine,
    admin_user: User,
) -> None:
    target = create_test_user(engine, "lifecycle-target", role=UserRole.REVIEWER)
    target_client = TestClient(client.app, base_url="https://testserver")
    login(target_client, "lifecycle-target")
    assert target_client.get("/auth/me").status_code == 200

    login(client, "admin")
    headers = csrf_headers(client)
    revoke = client.post(
        f"/admin/users/{target.id}/revoke-sessions",
        headers=headers,
    )
    assert revoke.status_code == 200
    assert target_client.get("/auth/me").status_code == 401

    login(target_client, "lifecycle-target")
    reset = client.post(
        f"/admin/users/{target.id}/reset-password",
        json={"temporary_password": "temporary password 123"},
        headers=headers,
    )
    assert reset.status_code == 200
    assert reset.json()["must_change_password"] is True
    assert target_client.get("/auth/me").status_code == 401

    login_csrf = target_client.get("/auth/login-csrf")
    login_response = target_client.post(
        "/auth/login",
        json={
            "username": "lifecycle-target",
            "password": "temporary password 123",
        },
        headers={"X-CSRF-Token": login_csrf.json()["csrf_token"]},
    )
    assert login_response.status_code == 200
    assert login_response.json()["user"]["must_change_password"] is True

    change = target_client.post(
        "/auth/change-password",
        json={
            "current_password": "temporary password 123",
            "new_password": "new sufficiently strong password",
        },
        headers=csrf_headers(target_client),
    )
    assert change.status_code == 204
    assert "Max-Age=0" in change.headers["set-cookie"]
    assert target_client.get("/auth/me").status_code == 401

    old_password_client = TestClient(client.app, base_url="https://testserver")
    old_login_csrf = old_password_client.get("/auth/login-csrf")
    old_login = old_password_client.post(
        "/auth/login",
        json={
            "username": "lifecycle-target",
            "password": "temporary password 123",
        },
        headers={"X-CSRF-Token": old_login_csrf.json()["csrf_token"]},
    )
    assert old_login.status_code == 401
    old_password_client.close()

    login_csrf = target_client.get("/auth/login-csrf")
    new_login = target_client.post(
        "/auth/login",
        json={
            "username": "lifecycle-target",
            "password": "new sufficiently strong password",
        },
        headers={"X-CSRF-Token": login_csrf.json()["csrf_token"]},
    )
    assert new_login.status_code == 200
    assert new_login.json()["user"]["must_change_password"] is False

    with Session(engine) as session:
        stored = session.get(User, target.id)
        assert stored is not None
        assert stored.must_change_password is False
        assert verify_password(
            stored.password_hash,
            "new sufficiently strong password",
        )
        events = session.scalars(
            select(AuditEvent).where(AuditEvent.target_id == target.id)
        ).all()
    assert {event.event_type for event in events} >= {
        "user_sessions_revoked",
        "user_password_reset",
        "user_password_changed",
    }
    target_client.close()


def test_lifecycle_actions_require_admin_and_csrf(
    client: TestClient,
    engine,
) -> None:
    create_test_user(engine, "lifecycle-reviewer", role=UserRole.REVIEWER)
    target = create_test_user(engine, "lifecycle-denied", role=UserRole.REVIEWER)
    login(client, "lifecycle-reviewer")

    revoke = client.post(f"/admin/users/{target.id}/revoke-sessions")
    reset = client.post(
        f"/admin/users/{target.id}/reset-password",
        json={"temporary_password": "temporary password 123"},
    )
    assert revoke.status_code == 403
    assert reset.status_code == 403


def test_password_change_rejects_wrong_current_password(
    client: TestClient,
    engine,
    admin_user: User,
) -> None:
    create_test_user(engine, "change-target", role=UserRole.REVIEWER)
    target_client = TestClient(client.app, base_url="https://testserver")
    login(target_client, "change-target")
    response = target_client.post(
        "/auth/change-password",
        json={
            "current_password": "wrong password",
            "new_password": "new sufficiently strong password",
        },
        headers=csrf_headers(target_client),
    )
    assert response.status_code == 401
    target_client.close()


def test_reset_unknown_user_and_password_validation(
    client: TestClient,
    engine,
    admin_user: User,
) -> None:
    login(client, "admin")
    headers = csrf_headers(client)
    unknown = client.post(
        "/admin/users/00000000-0000-0000-0000-000000000001/reset-password",
        json={"temporary_password": "temporary password 123"},
        headers=headers,
    )
    assert unknown.status_code == 404

    target = create_test_user(engine, "validation-target", role=UserRole.REVIEWER)
    weak = client.post(
        f"/admin/users/{target.id}/reset-password",
        json={"temporary_password": "short"},
        headers=headers,
    )
    assert weak.status_code == 422

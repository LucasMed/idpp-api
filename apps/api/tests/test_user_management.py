from __future__ import annotations

from concurrent.futures import ThreadPoolExecutor
from threading import Barrier

import pytest
from sqlalchemy import func, select
from sqlalchemy.orm import Session
from starlette.testclient import TestClient

from idpp.app import create_app
from idpp.config import Settings
from idpp.models import AuditEvent, User, UserRole
from idpp.users import InitialAdministratorAlreadyExists, create_initial_admin
from tests.conftest import create_test_user, csrf_headers, login


def test_initial_admin_bootstrap_is_audited_as_system(engine) -> None:
    with Session(engine) as session, session.begin():
        admin = create_initial_admin(
            session,
            username="first-admin",
            password="correct horse battery staple",
        )
        admin_id = admin.id

    with Session(engine) as session:
        event = session.scalar(select(AuditEvent).where(AuditEvent.event_type == "user_created"))
        assert event is not None
        assert event.actor_type.value == "system"
        assert event.actor_system == "bootstrap_admin"
        assert event.actor_user_id is None
        assert event.target_id == admin_id

    with Session(engine) as session, session.begin():
        with pytest.raises(InitialAdministratorAlreadyExists):
            create_initial_admin(
                session,
                username="second-admin",
                password="another sufficiently long passphrase",
            )


def test_username_and_role_changes_create_audit_events(
    client: TestClient, engine, admin_user: User
) -> None:
    reviewer = create_test_user(engine, "reviewer", role=UserRole.REVIEWER)
    login(client, "admin")
    response = client.patch(
        f"/admin/users/{reviewer.id}",
        json={"username": "reviewer-renamed", "role": "admin"},
        headers=csrf_headers(client),
    )

    assert response.status_code == 200
    assert response.json()["username"] == "reviewer-renamed"
    assert response.json()["role"] == "admin"

    with Session(engine) as session:
        events = session.scalars(
            select(AuditEvent)
            .where(AuditEvent.target_id == reviewer.id)
            .order_by(AuditEvent.event_type)
        ).all()
    assert {event.event_type for event in events} == {
        "user_role_changed",
        "user_updated",
    }
    assert all(event.actor_user_id == admin_user.id for event in events)


def test_usernames_are_case_insensitively_unique(
    client: TestClient, engine, admin_user: User
) -> None:
    login(client, "admin")
    headers = csrf_headers(client)
    payload = {
        "username": "Reviewer",
        "password": "another sufficiently long passphrase",
        "role": "reviewer",
    }

    first = client.post("/admin/users", json=payload, headers=headers)
    duplicate = client.post(
        "/admin/users",
        json={**payload, "username": "reviewer"},
        headers=headers,
    )

    assert first.status_code == 201
    assert duplicate.status_code == 409
    with Session(engine) as session:
        users = session.scalars(select(User).where(User.username_normalized == "reviewer")).all()
        events = session.scalars(
            select(AuditEvent).where(AuditEvent.target_id == users[0].id)
        ).all()
    assert len(users) == 1
    assert len(events) == 1
    assert events[0].actor_user_id == admin_user.id


@pytest.mark.parametrize(
    ("role", "must_change_password"),
    [
        (UserRole.REVIEWER, True),
        (UserRole.SUBMITTER, True),
        (UserRole.ADMIN, False),
    ],
)
def test_new_accounts_require_temporary_password_change_by_role(
    client: TestClient,
    admin_user: User,
    role: UserRole,
    must_change_password: bool,
) -> None:
    login(client, "admin")
    payload = {
        "username": f"first-{role.value}",
        "role": role.value,
    }
    if role is UserRole.ADMIN:
        payload["password"] = "administrator password 123"

    response = client.post(
        "/admin/users",
        json=payload,
        headers=csrf_headers(client),
    )

    assert response.status_code == 201
    assert response.json()["must_change_password"] is must_change_password
    if must_change_password:
        temporary_password = response.json()["temporary_password"]
        assert isinstance(temporary_password, str)
        assert len(temporary_password) >= 12
    else:
        temporary_password = payload["password"]
        assert "temporary_password" not in response.json()

    listed_user = next(
        user
        for user in client.get("/admin/users").json()
        if user["id"] == response.json()["id"]
    )
    assert "temporary_password" not in listed_user

    user_client = TestClient(client.app, base_url="https://testserver")
    login_csrf = user_client.get("/auth/login-csrf")
    login_response = user_client.post(
        "/auth/login",
        json={
            "username": f"first-{role.value}",
            "password": temporary_password,
        },
        headers={"X-CSRF-Token": login_csrf.json()["csrf_token"]},
    )

    assert login_response.status_code == 200
    assert login_response.json()["user"]["must_change_password"] is must_change_password
    assert "temporary_password" not in login_response.json()["user"]
    assert user_client.get("/intake-attempts").status_code == (
        403 if must_change_password else 200
    )
    if must_change_password:
        change = user_client.post(
            "/auth/change-password",
            json={
                "current_password": temporary_password,
                "new_password": "new sufficiently strong password",
            },
            headers=csrf_headers(user_client),
        )
        assert change.status_code == 204
    user_client.close()


def test_short_explicit_temporary_password_is_rejected(
    client: TestClient,
    admin_user: User,
) -> None:
    login(client, "admin")
    response = client.post(
        "/admin/users",
        json={
            "username": "short-temporary-password",
            "password": "short",
            "role": "reviewer",
        },
        headers=csrf_headers(client),
    )

    assert response.status_code == 422
    assert "12 characters" in str(response.json()["detail"])


def test_admin_account_creation_still_requires_a_password(
    client: TestClient,
    admin_user: User,
) -> None:
    login(client, "admin")
    response = client.post(
        "/admin/users",
        json={"username": "admin-without-password", "role": "admin"},
        headers=csrf_headers(client),
    )

    assert response.status_code == 422


def test_concurrent_admin_demotion_never_removes_last_admin(engine) -> None:
    first_admin = create_test_user(engine, "admin-a", role=UserRole.ADMIN)
    second_admin = create_test_user(engine, "admin-b", role=UserRole.ADMIN)
    settings = Settings(
        database_url="unused-by-injected-engine",
        csrf_secret="test-only-csrf-secret-with-sufficient-length",
    )
    clients = [
        TestClient(
            create_app(settings=settings, engine=engine),
            base_url="https://testserver",
        )
        for _ in range(2)
    ]
    login(clients[0], "admin-a")
    login(clients[1], "admin-b")
    headers = [csrf_headers(client) for client in clients]
    barrier = Barrier(2)

    def demote(client: TestClient, user_id, csrf_header: dict[str, str]) -> int:
        barrier.wait()
        return client.patch(
            f"/admin/users/{user_id}",
            json={"role": "reviewer"},
            headers=csrf_header,
        ).status_code

    with ThreadPoolExecutor(max_workers=2) as pool:
        results = list(
            pool.map(
                lambda args: demote(*args),
                [
                    (clients[0], first_admin.id, headers[0]),
                    (clients[1], second_admin.id, headers[1]),
                ],
            )
        )

    assert sorted(results) == [200, 409]
    with Session(engine) as session:
        active_admins = session.scalar(
            select(func.count())
            .select_from(User)
            .where(
                User.role == UserRole.ADMIN,
                User.is_active.is_(True),
            )
        )
    assert active_admins == 1
    for client in clients:
        client.close()

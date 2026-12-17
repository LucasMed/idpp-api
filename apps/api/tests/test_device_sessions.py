from __future__ import annotations

import hashlib
from concurrent.futures import ThreadPoolExecutor
from datetime import UTC, datetime, timedelta
from threading import Barrier

from sqlalchemy import select
from sqlalchemy.orm import Session
from starlette.testclient import TestClient

from idpp.models import (
    AuditEvent,
    AuthSession,
    DeviceLoginAttempt,
    DeviceRefreshToken,
    User,
    UserRole,
)
from tests.conftest import create_test_user, csrf_headers, login

PASSWORD = "correct horse battery staple"


def device_login(
    client: TestClient,
    username: str,
    password: str = PASSWORD,
):
    return client.post(
        "/auth/device/login",
        json={"username": username, "password": password},
    )


def bearer(token: str) -> dict[str, str]:
    return {"Authorization": f"Bearer {token}"}


def refresh(client: TestClient, refresh_token: str):
    return client.post(
        "/auth/device/refresh",
        json={"refresh_token": refresh_token},
    )


def test_device_login_returns_opaque_hashed_tokens_and_authenticates_bearer(
    client: TestClient,
    engine,
) -> None:
    user = create_test_user(engine, "mobile-user", role=UserRole.REVIEWER)

    response = device_login(client, "mobile-user")

    assert response.status_code == 200
    assert "set-cookie" not in response.headers
    payload = response.json()
    assert payload["token_type"] == "Bearer"
    assert payload["user"]["id"] == str(user.id)
    assert payload["user"]["username"] == "mobile-user"
    assert payload["user"]["role"] == "reviewer"
    assert "review_cases:read" in payload["user"]["permissions"]
    access_token = payload["access_token"]
    refresh_token = payload["refresh_token"]
    assert access_token != refresh_token
    assert len(access_token) >= 32
    assert len(refresh_token) >= 32

    now = datetime.now(UTC)
    access_expires_at = datetime.fromisoformat(payload["access_expires_at"])
    refresh_expires_at = datetime.fromisoformat(payload["refresh_expires_at"])
    assert timedelta(minutes=13) <= access_expires_at - now <= timedelta(minutes=17)
    assert timedelta(days=29) <= refresh_expires_at - now <= timedelta(days=31)

    with Session(engine) as session:
        auth_session = session.scalar(select(AuthSession))
        assert auth_session is not None
        assert auth_session.session_type == "device"
        assert auth_session.token_hash == hashlib.sha256(access_token.encode()).hexdigest()
        assert auth_session.token_hash != access_token
        assert auth_session.revoked_at is None
        refresh_row = session.scalar(select(DeviceRefreshToken))
        assert refresh_row is not None
        assert refresh_row.session_id == auth_session.id
        assert refresh_row.token_hash == hashlib.sha256(refresh_token.encode()).hexdigest()
        assert refresh_row.token_hash != refresh_token
        assert refresh_row.rotated_at is None
        assert refresh_row.revoked_at is None
        event = session.scalar(select(AuditEvent).where(AuditEvent.event_type == "device_login"))
        assert event is not None
        assert event.actor_user_id == user.id
        assert event.target_id == user.id
        serialized_details = str(event.details)
        assert access_token not in serialized_details
        assert refresh_token not in serialized_details

    me = client.get("/auth/me", headers=bearer(access_token))
    assert me.status_code == 200
    assert me.json()["username"] == "mobile-user"
    assert me.json()["permissions"] == payload["user"]["permissions"]

    # Device access tokens are not cookie sessions.
    assert (
        client.get(
            "/auth/me",
            headers={"Cookie": f"idpp_session={access_token}"},
        ).status_code
        == 401
    )
    assert (
        client.get("/auth/me", headers={"Authorization": f"Basic {access_token}"}).status_code
        == 401
    )
    assert client.get("/auth/me", headers={"Authorization": "Bearer"}).status_code == 401
    assert client.get("/auth/me", headers=bearer("not-a-token")).status_code == 401


def test_device_login_returns_generic_failure_for_unknown_or_bad_password(
    client: TestClient,
    engine,
) -> None:
    create_test_user(engine, "known-user", role=UserRole.SUBMITTER)

    wrong = device_login(client, "known-user", "wrong password")
    unknown = device_login(client, "nobody", "wrong password")
    assert wrong.status_code == 401
    assert unknown.status_code == 401
    assert wrong.json() == {"detail": "Invalid username or password."}
    assert unknown.json() == {"detail": "Invalid username or password."}

    malformed = client.post(
        "/auth/device/login",
        json={"username": "no whitespace allowed", "password": "wrong password"},
    )
    assert malformed.status_code == 401

    ok = device_login(client, "known-user")
    assert ok.status_code == 200


def test_device_refresh_rotates_tokens_and_reuse_revokes_family(
    client: TestClient,
    engine,
) -> None:
    user = create_test_user(engine, "rotator", role=UserRole.SUBMITTER)
    first = device_login(client, "rotator").json()

    rotated = refresh(client, first["refresh_token"])
    assert rotated.status_code == 200
    second = rotated.json()
    assert second["access_token"] != first["access_token"]
    assert second["refresh_token"] != first["refresh_token"]
    assert client.get("/auth/me", headers=bearer(first["access_token"])).status_code == 401
    assert client.get("/auth/me", headers=bearer(second["access_token"])).status_code == 200

    rotated_again = refresh(client, second["refresh_token"])
    assert rotated_again.status_code == 200
    third = rotated_again.json()

    with Session(engine) as session:
        rows = session.scalars(select(DeviceRefreshToken)).all()
        assert len(rows) == 3
        assert sum(row.rotated_at is not None for row in rows) == 2
        session_row = session.scalar(select(AuthSession))
        assert session_row is not None
        assert session_row.revoked_at is None

    reuse = refresh(client, first["refresh_token"])
    assert reuse.status_code == 401
    assert reuse.json() == {"detail": "Invalid refresh token."}
    assert first["refresh_token"] not in reuse.text
    assert client.get("/auth/me", headers=bearer(third["access_token"])).status_code == 401
    assert refresh(client, third["refresh_token"]).status_code == 401

    with Session(engine) as session:
        session_row = session.scalar(select(AuthSession))
        assert session_row is not None
        assert session_row.revoked_at is not None
        rows = session.scalars(select(DeviceRefreshToken)).all()
        assert all(row.revoked_at is not None for row in rows)
        events = session.scalars(select(AuditEvent)).all()
        reuse_events = [
            event for event in events if event.event_type == "device_refresh_reuse_detected"
        ]
        assert len(reuse_events) == 1
        assert reuse_events[0].actor_user_id == user.id
        assert reuse_events[0].target_id == user.id
        serialized_details = str(reuse_events[0].details)
        assert first["refresh_token"] not in serialized_details
        assert second["refresh_token"] not in serialized_details
        refresh_events = [event for event in events if event.event_type == "device_refresh"]
        assert len(refresh_events) == 2


def test_device_refresh_handles_unknown_expired_and_expired_access_tokens(
    client: TestClient,
    engine,
) -> None:
    create_test_user(engine, "expiring", role=UserRole.SUBMITTER)
    assert refresh(client, "unknown-token").status_code == 401

    first = device_login(client, "expiring").json()
    with Session(engine) as session, session.begin():
        auth_session = session.scalar(select(AuthSession))
        assert auth_session is not None
        auth_session.expires_at = datetime.now(UTC) - timedelta(seconds=1)

    assert client.get("/auth/me", headers=bearer(first["access_token"])).status_code == 401
    refreshed = refresh(client, first["refresh_token"])
    assert refreshed.status_code == 200
    second = refreshed.json()
    assert client.get("/auth/me", headers=bearer(second["access_token"])).status_code == 200

    with Session(engine) as session, session.begin():
        for row in session.scalars(select(DeviceRefreshToken)).all():
            row.expires_at = datetime.now(UTC) - timedelta(seconds=1)

    expired = refresh(client, second["refresh_token"])
    assert expired.status_code == 401
    assert expired.json() == {"detail": "Invalid refresh token."}


def test_device_logout_revokes_family_and_records_audit_event(
    client: TestClient,
    engine,
) -> None:
    user = create_test_user(engine, "logging-out", role=UserRole.SUBMITTER)
    payload = device_login(client, "logging-out").json()

    response = client.post(
        "/auth/device/logout",
        headers=bearer(payload["access_token"]),
    )

    assert response.status_code == 204
    assert client.get("/auth/me", headers=bearer(payload["access_token"])).status_code == 401
    assert refresh(client, payload["refresh_token"]).status_code == 401
    with Session(engine) as session:
        auth_session = session.scalar(select(AuthSession))
        assert auth_session is not None
        assert auth_session.revoked_at is not None
        refresh_row = session.scalar(select(DeviceRefreshToken))
        assert refresh_row is not None
        assert refresh_row.revoked_at is not None
        event = session.scalar(select(AuditEvent).where(AuditEvent.event_type == "device_logout"))
        assert event is not None
        assert event.actor_user_id == user.id
        assert event.target_id == user.id
        assert payload["access_token"] not in str(event.details)
        assert payload["refresh_token"] not in str(event.details)


def test_device_tokens_enforce_must_change_password_restrictions(
    client: TestClient,
    engine,
) -> None:
    user = create_test_user(engine, "temp-user", role=UserRole.REVIEWER)
    with Session(engine) as session, session.begin():
        stored = session.get(User, user.id)
        assert stored is not None
        stored.must_change_password = True

    login_response = device_login(client, "temp-user")
    assert login_response.status_code == 200
    assert login_response.json()["user"]["must_change_password"] is True
    tokens = login_response.json()
    assert client.get("/auth/me", headers=bearer(tokens["access_token"])).status_code == 200

    blocked = client.get("/review-cases", headers=bearer(tokens["access_token"]))
    assert blocked.status_code == 403
    assert blocked.json()["detail"] == "Change your temporary password before continuing."

    rotated = refresh(client, tokens["refresh_token"])
    assert rotated.status_code == 200
    tokens_after_refresh = rotated.json()
    assert (
        client.get(
            "/review-cases",
            headers=bearer(tokens_after_refresh["access_token"]),
        ).status_code
        == 403
    )

    logout = client.post(
        "/auth/device/logout",
        headers=bearer(tokens_after_refresh["access_token"]),
    )
    assert logout.status_code == 204
    assert (
        client.get("/auth/me", headers=bearer(tokens_after_refresh["access_token"])).status_code
        == 401
    )

    tokens_after_login = device_login(client, "temp-user").json()
    change = client.post(
        "/auth/change-password",
        json={
            "current_password": PASSWORD,
            "new_password": "new sufficiently strong password",
        },
        headers=bearer(tokens_after_login["access_token"]),
    )
    assert change.status_code == 204
    assert (
        client.get("/auth/me", headers=bearer(tokens_after_login["access_token"])).status_code
        == 401
    )
    assert refresh(client, tokens_after_login["refresh_token"]).status_code == 401
    assert device_login(client, "temp-user").status_code == 401

    relogin = device_login(client, "temp-user", "new sufficiently strong password")
    assert relogin.status_code == 200
    assert relogin.json()["user"]["must_change_password"] is False
    assert (
        client.get("/review-cases", headers=bearer(relogin.json()["access_token"])).status_code
        == 200
    )


def test_cookie_csrf_flow_remains_and_bearer_requests_are_exempt(
    client: TestClient,
    engine,
    admin_user: User,
) -> None:
    login(client, "admin")
    assert client.get("/auth/me").status_code == 200

    cookie_logout_without_csrf = client.post("/auth/logout")
    assert cookie_logout_without_csrf.status_code == 403

    cookie_device_logout = client.post(
        "/auth/device/logout",
        headers=csrf_headers(client),
    )
    assert cookie_device_logout.status_code == 403
    assert client.get("/auth/me").status_code == 200

    tokens = device_login(client, "admin").json()
    bearer_logout_without_csrf = client.post(
        "/auth/logout",
        headers=bearer(tokens["access_token"]),
    )
    assert bearer_logout_without_csrf.status_code == 204
    assert client.get("/auth/me", headers=bearer(tokens["access_token"])).status_code == 401
    assert refresh(client, tokens["refresh_token"]).status_code == 401


def test_admin_session_revocation_and_account_disable_revoke_device_families(
    client: TestClient,
    engine,
    admin_user: User,
) -> None:
    target = create_test_user(engine, "managed-user", role=UserRole.REVIEWER)
    first = device_login(client, "managed-user").json()
    admin_client = TestClient(client.app, base_url="https://testserver")
    login(admin_client, "admin")

    revoke = admin_client.post(
        f"/admin/users/{target.id}/revoke-sessions",
        headers=csrf_headers(admin_client),
    )
    assert revoke.status_code == 200
    assert client.get("/auth/me", headers=bearer(first["access_token"])).status_code == 401
    assert refresh(client, first["refresh_token"]).status_code == 401

    second = device_login(client, "managed-user").json()
    disable = admin_client.patch(
        f"/admin/users/{target.id}",
        json={"is_active": False},
        headers=csrf_headers(admin_client),
    )
    assert disable.status_code == 200
    assert client.get("/auth/me", headers=bearer(second["access_token"])).status_code == 401
    assert refresh(client, second["refresh_token"]).status_code == 401

    with Session(engine) as session:
        sessions = session.scalars(
            select(AuthSession).where(AuthSession.user_id == target.id)
        ).all()
        assert len(sessions) == 2
        assert all(auth_session.revoked_at is not None for auth_session in sessions)
        refresh_tokens = session.scalars(select(DeviceRefreshToken)).all()
        assert refresh_tokens
        assert all(row.revoked_at is not None for row in refresh_tokens)
    admin_client.close()


def test_admin_password_reset_revokes_device_family(
    client: TestClient,
    engine,
    admin_user: User,
) -> None:
    target = create_test_user(engine, "reset-target", role=UserRole.REVIEWER)
    tokens = device_login(client, "reset-target").json()
    admin_client = TestClient(client.app, base_url="https://testserver")
    login(admin_client, "admin")

    reset = admin_client.post(
        f"/admin/users/{target.id}/reset-password",
        json={"temporary_password": "temporary password 123"},
        headers=csrf_headers(admin_client),
    )

    assert reset.status_code == 200
    assert client.get("/auth/me", headers=bearer(tokens["access_token"])).status_code == 401
    assert refresh(client, tokens["refresh_token"]).status_code == 401
    relogin = device_login(client, "reset-target", "temporary password 123")
    assert relogin.status_code == 200
    assert relogin.json()["user"]["must_change_password"] is True
    admin_client.close()


def test_device_login_is_throttled_after_repeated_failures(
    client: TestClient,
    engine,
) -> None:
    create_test_user(engine, "throttled-user", role=UserRole.SUBMITTER)
    for _ in range(5):
        assert device_login(client, "throttled-user", "wrong password").status_code == 401

    blocked = device_login(client, "throttled-user")
    assert blocked.status_code == 429
    assert blocked.json() == {"detail": "Too many login attempts. Try again later."}
    assert int(blocked.headers["Retry-After"]) > 0
    assert PASSWORD not in blocked.text

    with Session(engine) as session, session.begin():
        attempt = session.get(DeviceLoginAttempt, "throttled-user")
        assert attempt is not None
        assert attempt.failed_attempts == 5
        attempt.window_started_at = datetime.now(UTC) - timedelta(seconds=1000)

    assert device_login(client, "throttled-user").status_code == 200
    with Session(engine) as session:
        assert session.get(DeviceLoginAttempt, "throttled-user") is None


def test_concurrent_failed_device_logins_are_throttled_without_server_errors(
    client: TestClient,
    engine,
) -> None:
    create_test_user(engine, "concurrent-user", role=UserRole.SUBMITTER)
    workers = 8
    barrier = Barrier(workers)

    def attempt() -> int:
        worker_client = TestClient(client.app, base_url="https://testserver")
        try:
            barrier.wait(timeout=5)
            response = device_login(worker_client, "concurrent-user", "wrong password")
            return response.status_code
        finally:
            worker_client.close()

    with ThreadPoolExecutor(max_workers=workers) as executor:
        statuses = list(executor.map(lambda _: attempt(), range(workers)))

    assert statuses.count(500) == 0
    assert statuses.count(401) == 5
    assert statuses.count(429) == workers - 5
    with Session(engine) as session:
        attempt_row = session.get(DeviceLoginAttempt, "concurrent-user")
        assert attempt_row is not None
        assert attempt_row.failed_attempts == 5


def test_openapi_lists_device_session_endpoints(client: TestClient) -> None:
    schema = client.get("/openapi.json").json()
    assert {
        "/auth/device/login",
        "/auth/device/refresh",
        "/auth/device/logout",
    } <= set(schema["paths"])

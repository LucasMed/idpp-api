from __future__ import annotations

from datetime import UTC, datetime, timedelta
from uuid import UUID

from sqlalchemy.orm import Session
from starlette.testclient import TestClient

from idpp.models import ActorType, AuditEvent, UserRole
from tests.conftest import create_test_user, login


def _event(
    session: Session,
    *,
    actor: object | None,
    event_type: str,
    target_type: str,
    target_id: UUID,
    occurred_at: datetime,
    details: dict[str, object] | None = None,
) -> AuditEvent:
    event = AuditEvent(
        actor_type=ActorType.HUMAN if actor is not None else ActorType.SYSTEM,
        actor_user_id=getattr(actor, "id", None),
        actor_system=None if actor is not None else "bootstrap_admin",
        event_type=event_type,
        target_type=target_type,
        target_id=target_id,
        details=details or {"safe": "value"},
        occurred_at=occurred_at,
    )
    session.add(event)
    return event


def test_audit_log_is_admin_only(client: TestClient, engine) -> None:
    admin = create_test_user(engine, "audit-admin", role=UserRole.ADMIN)
    create_test_user(engine, "audit-reviewer", role=UserRole.REVIEWER)
    create_test_user(engine, "audit-submitter", role=UserRole.SUBMITTER)

    login(client, "audit-reviewer")
    assert client.get("/admin/audit-events").status_code == 403
    login(client, "audit-submitter")
    assert client.get("/admin/audit-events").status_code == 403

    login(client, "audit-admin")
    response = client.get("/admin/audit-events")
    assert response.status_code == 200
    assert response.json() == []
    assert admin.id is not None


def test_audit_log_supports_actor_target_action_and_date_filters(
    client: TestClient,
    engine,
) -> None:
    admin = create_test_user(engine, "filter-admin", role=UserRole.ADMIN)
    target = create_test_user(engine, "filter-target", role=UserRole.REVIEWER)
    now = datetime.now(UTC)

    with Session(engine) as session, session.begin():
        first = _event(
            session,
            actor=admin,
            event_type="user_updated",
            target_type="user",
            target_id=target.id,
            occurred_at=now - timedelta(hours=2),
            details={
                "safe": "value",
                "password_hash": "must-not-leak",
                "session_token": "must-not-leak",
                "metadata": {"session_token": "must-not-leak-nested"},
            },
        )
        second = _event(
            session,
            actor=admin,
            event_type="user_disabled",
            target_type="user",
            target_id=target.id,
            occurred_at=now - timedelta(hours=1),
        )
        third = _event(
            session,
            actor=None,
            event_type="user_created",
            target_type="user",
            target_id=target.id,
            occurred_at=now,
        )
        session.flush()
        first_id = first.id
        second_id = second.id
        third_id = third.id

    login(client, "filter-admin")
    response = client.get(
        "/admin/audit-events",
        params={
            "actor_user_id": str(admin.id),
            "target_type": "user",
            "target_id": str(target.id),
            "action": "user_updated",
            "from": (now - timedelta(hours=3)).isoformat(),
            "to": now.isoformat(),
        },
    )
    assert response.status_code == 200
    body = response.json()
    assert [item["id"] for item in body] == [str(first_id)]
    assert body[0]["actor_username"] == "filter-admin"
    assert body[0]["actor_system"] is None
    assert body[0]["details"] == {"safe": "value", "metadata": {}}

    actor_only = client.get(
        "/admin/audit-events",
        params={"actor_user_id": str(admin.id)},
    )
    assert {item["action"] for item in actor_only.json()} == {
        "user_updated",
        "user_disabled",
    }

    target_only = client.get(
        "/admin/audit-events",
        params={"target_type": "user", "target_id": str(target.id)},
    )
    assert len(target_only.json()) == 3

    disabled = client.get(
        "/admin/audit-events",
        params={"action": "user_disabled"},
    )
    assert [item["id"] for item in disabled.json()] == [str(second_id)]

    system_events = client.get(
        "/admin/audit-events",
        params={"action": "user_created"},
    )
    assert system_events.status_code == 200
    assert system_events.json()[0]["actor_username"] is None
    assert system_events.json()[0]["actor_system"] == "bootstrap_admin"
    assert system_events.json()[0]["id"] == str(third_id)


def test_audit_log_rejects_invalid_date_range_and_paginates(
    client: TestClient,
    engine,
) -> None:
    create_test_user(engine, "page-admin", role=UserRole.ADMIN)
    now = datetime.now(UTC)
    with Session(engine) as session, session.begin():
        for index in range(3):
            _event(
                session,
                actor=None,
                event_type=f"test_event_{index}",
                target_type="test",
                target_id=UUID(int=index + 1),
                occurred_at=now - timedelta(minutes=index),
            )
        session.flush()

    login(client, "page-admin")
    invalid = client.get(
        "/admin/audit-events",
        params={
            "from": (now + timedelta(hours=1)).isoformat(),
            "to": now.isoformat(),
        },
    )
    assert invalid.status_code == 422

    naive_invalid = client.get(
        "/admin/audit-events",
        params={
            "from": "2026-01-01T00:00:00",
            "to": "2025-01-01T00:00:00",
        },
    )
    assert naive_invalid.status_code == 422

    blank_optional = client.get(
        "/admin/audit-events",
        params={
            "actor_user_id": "",
            "target_id": "",
            "target_type": "",
            "action": "",
            "from": "",
            "to": "",
        },
    )
    assert blank_optional.status_code == 200
    assert len(blank_optional.json()) == 3

    page = client.get(
        "/admin/audit-events",
        params={"limit": 1, "offset": 1},
    )
    assert page.status_code == 200
    body = page.json()
    assert len(body) == 1

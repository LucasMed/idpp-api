from __future__ import annotations

from pathlib import Path
from uuid import NAMESPACE_URL, uuid5

from alembic import command
from alembic.config import Config
from sqlalchemy import delete, inspect, select, text
from sqlalchemy.orm import Session

from idpp.models import AuditEvent, Permission, Role, User, UserRole, role_code, role_permissions
from idpp.permissions import (
    BUILTIN_ROLE_PERMISSION_CODES,
    PERMISSION_CATALOG,
    PermissionCode,
)
from idpp.security import hash_password
from tests.conftest import create_test_user, csrf_headers, login


def test_admin_can_list_role_catalog_and_create_audited_role(engine, client) -> None:
    create_test_user(engine, "role-admin", role=UserRole.ADMIN)
    login(client, "role-admin")

    permissions_response = client.get("/admin/permissions")
    roles_response = client.get("/admin/roles")
    create_response = client.post(
        "/admin/roles",
        headers=csrf_headers(client),
        json={
            "code": "custom_reviewer",
            "name": "Custom Reviewer",
            "description": "Reviews assigned documents.",
            "permission_codes": ["documents:read_all", "review_cases:read"],
        },
    )

    assert permissions_response.status_code == 200
    assert len(permissions_response.json()) == len(PERMISSION_CATALOG)
    assert roles_response.status_code == 200
    assert {role["code"] for role in roles_response.json()} >= {
        "admin",
        "reviewer",
        "submitter",
    }
    assert create_response.status_code == 201
    assert create_response.json() == {
        "code": "custom_reviewer",
        "name": "Custom Reviewer",
        "description": "Reviews assigned documents.",
        "is_system": False,
        "is_active": True,
        "permission_codes": ["documents:read_all", "review_cases:read"],
    }
    duplicate_response = client.post(
        "/admin/roles",
        headers=csrf_headers(client),
        json={
            "code": "custom_reviewer",
            "name": "Custom Reviewer",
            "description": "Reviews assigned documents.",
            "permission_codes": ["documents:read_all", "review_cases:read"],
        },
    )
    assert duplicate_response.status_code == 409

    with Session(engine) as session:
        event = session.scalar(select(AuditEvent).where(AuditEvent.event_type == "role_created"))
        assert event is not None
        assert event.target_type == "role"
        assert event.target_id == uuid5(NAMESPACE_URL, "idpp:role:custom_reviewer")
        assert event.details == {
            "code": "custom_reviewer",
            "name": "Custom Reviewer",
            "permission_codes": ["documents:read_all", "review_cases:read"],
        }


def test_role_creation_rejects_unknown_permissions_and_requires_csrf(engine, client) -> None:
    create_test_user(engine, "role-admin-validation", role=UserRole.ADMIN)
    login(client, "role-admin-validation")
    payload = {
        "code": "custom_operator",
        "name": "Custom Operator",
        "description": None,
        "permission_codes": ["not:a_permission"],
    }

    missing_csrf_response = client.post("/admin/roles", json=payload)
    invalid_permission_response = client.post(
        "/admin/roles",
        headers=csrf_headers(client),
        json=payload,
    )
    payload["code"] = "custom_role_manager"
    payload["permission_codes"] = ["roles:manage"]
    protected_permission_response = client.post(
        "/admin/roles",
        headers=csrf_headers(client),
        json=payload,
    )

    assert missing_csrf_response.status_code == 403
    assert invalid_permission_response.status_code == 422
    assert protected_permission_response.status_code == 422
    with Session(engine) as session:
        assert session.get(Role, "custom_operator") is None
        assert session.get(Role, "custom_role_manager") is None


def test_non_admin_cannot_read_or_create_roles(client, engine) -> None:
    create_test_user(engine, "role-reviewer", role=UserRole.REVIEWER)
    login(client, "role-reviewer")

    listing_response = client.get("/admin/roles")
    create_response = client.post(
        "/admin/roles",
        headers=csrf_headers(client),
        json={
            "code": "unauthorized_role",
            "name": "Unauthorized Role",
            "permission_codes": [],
        },
    )

    assert listing_response.status_code == 403
    assert create_response.status_code == 403
    with Session(engine) as session:
        assert session.get(Role, "unauthorized_role") is None


def test_role_permissions_migration_preserves_existing_user_role(engine) -> None:
    with Session(engine) as session:
        user = User(
            username="migration-submitter",
            username_normalized="migration-submitter",
            password_hash=hash_password("correct horse battery staple"),
            role=UserRole.SUBMITTER,
            is_active=True,
        )
        session.add(user)
        session.commit()
        user_id = user.id

    config = Config(Path(__file__).resolve().parents[1] / "alembic.ini")
    command.downgrade(config, "d2f8c4a9e1b3")
    command.upgrade(config, "head")

    inspector = inspect(engine)
    assert {"roles", "permissions", "role_permissions"} <= set(inspector.get_table_names())
    with engine.connect() as connection:
        role_codes = set(connection.execute(text("SELECT code FROM roles")).scalars())
        assert {"admin", "reviewer", "submitter"} <= role_codes

        permission_codes = set(connection.execute(text("SELECT code FROM permissions")).scalars())
        assignments = set(
            connection.execute(
                text("SELECT role_code, permission_code FROM role_permissions")
            ).all()
        )

    expected_permission_codes = {
        "roles:manage",
        "users:read",
        "users:manage",
        "audit:read",
        "documents:upload",
        "documents:read_all",
        "documents:read_own",
        "documents:correct",
        "processing_runs:read",
        "processing_runs:verify",
        "processing_issues:read",
        "intake_attempts:read_all",
        "intake_attempts:read_own",
        "review_cases:read",
        "review_cases:assign",
        "review_cases:resolve",
        "review_cases:reopen",
        "review_cases:cancel",
    }
    expected_assignments = (
        {("admin", permission_code) for permission_code in expected_permission_codes}
        | {
            ("reviewer", permission_code)
            for permission_code in {
                "documents:upload",
                "documents:read_all",
                "documents:correct",
                "processing_runs:read",
                "processing_runs:verify",
                "processing_issues:read",
                "intake_attempts:read_all",
                "review_cases:read",
                "review_cases:assign",
                "review_cases:resolve",
                "review_cases:reopen",
                "review_cases:cancel",
            }
        }
        | {
            ("submitter", permission_code)
            for permission_code in {
                "documents:upload",
                "documents:read_own",
                "processing_runs:read",
                "processing_runs:verify",
                "intake_attempts:read_own",
            }
        }
    )
    catalog_permission_codes = {permission.code.value for permission in PERMISSION_CATALOG}
    catalog_assignments = {
        (role_name, permission_code)
        for role_name, permission_codes in BUILTIN_ROLE_PERMISSION_CODES.items()
        for permission_code in permission_codes
    }
    assert catalog_permission_codes == expected_permission_codes
    assert catalog_assignments == expected_assignments
    assert permission_codes == expected_permission_codes
    assert assignments == catalog_assignments
    assert all(role_code == "admin" for role_code, code in assignments if code == "roles:manage")

    with Session(engine) as session:
        persisted_user = session.get(User, user_id)
        assert persisted_user is not None
        assert persisted_user.role is UserRole.SUBMITTER


def test_custom_role_code_round_trips_through_user_model(engine) -> None:
    custom_role_code = "custom_reviewer"
    with Session(engine) as session:
        role = Role(code=custom_role_code, name="Custom Reviewer")
        user = User(
            username="custom-role-user",
            username_normalized="custom-role-user",
            password_hash=hash_password("correct horse battery staple"),
            role=custom_role_code,
            is_active=True,
        )
        session.add_all([role, user])
        session.commit()
        user_id = user.id

    try:
        with Session(engine) as session:
            persisted_user = session.get(User, user_id)
            assert persisted_user is not None
            assert persisted_user.role == custom_role_code
            assert role_code(persisted_user.role) == custom_role_code
            assert persisted_user.role_definition.code == custom_role_code
    finally:
        with Session(engine) as session:
            persisted_user = session.get(User, user_id)
            persisted_role = session.get(Role, custom_role_code)
            if persisted_user is not None:
                session.delete(persisted_user)
            if persisted_role is not None:
                session.delete(persisted_role)
            session.commit()


def _create_role_user(engine, username: str, permission_codes: set[PermissionCode]) -> None:
    custom_role_code = f"custom_{username.replace('-', '_')}"
    with Session(engine) as session:
        permission_records = [
            session.get(Permission, permission_code.value) for permission_code in permission_codes
        ]
        if any(permission is None for permission in permission_records):
            raise AssertionError("The test role references an unknown permission.")
        role = Role(
            code=custom_role_code,
            name=f"Custom role for {username}",
            permissions=[permission for permission in permission_records if permission is not None],
        )
        user = User(
            username=username,
            username_normalized=username,
            password_hash=hash_password("correct horse battery staple"),
            role=custom_role_code,
            is_active=True,
        )
        session.add_all([role, user])
        session.commit()


def test_custom_role_permission_grants_document_listing(engine, client) -> None:
    _create_role_user(
        engine,
        "document-reader",
        {PermissionCode.DOCUMENTS_READ_ALL},
    )
    login(client, "document-reader")

    response = client.get("/documents")

    assert response.status_code == 200
    assert response.json() == []


def test_reviewer_without_required_permission_is_denied(engine, client) -> None:
    create_test_user(engine, "permissionless-reviewer", role=UserRole.REVIEWER)
    with Session(engine) as session:
        session.execute(
            delete(role_permissions).where(
                role_permissions.c.role_code == "reviewer",
                role_permissions.c.permission_code == PermissionCode.REVIEW_CASES_READ.value,
            )
        )
        session.commit()

    try:
        login(client, "permissionless-reviewer")
        response = client.get("/review-cases")
        assert response.status_code == 403
    finally:
        with Session(engine) as session:
            reviewer = session.get(Role, "reviewer")
            permission = session.get(Permission, PermissionCode.REVIEW_CASES_READ.value)
            if (
                reviewer is not None
                and permission is not None
                and permission not in reviewer.permissions
            ):
                reviewer.permissions.append(permission)
            session.commit()


def test_inactive_role_cannot_use_assigned_permission(engine, client) -> None:
    create_test_user(engine, "inactive-reviewer", role=UserRole.REVIEWER)
    with Session(engine) as session:
        reviewer = session.get(Role, "reviewer")
        assert reviewer is not None
        reviewer.is_active = False
        session.commit()

    try:
        login(client, "inactive-reviewer")
        response = client.get("/review-cases")
        assert response.status_code == 403
    finally:
        with Session(engine) as session:
            reviewer = session.get(Role, "reviewer")
            if reviewer is not None:
                reviewer.is_active = True
            session.commit()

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


def test_admin_can_update_custom_role_and_audit_changes(engine, client) -> None:
    create_test_user(engine, "role-update-admin", role=UserRole.ADMIN)
    login(client, "role-update-admin")
    create_response = client.post(
        "/admin/roles",
        headers=csrf_headers(client),
        json={
            "code": "custom_editor",
            "name": "Custom Editor",
            "description": "Original description.",
            "permission_codes": ["documents:read_all"],
        },
    )
    assert create_response.status_code == 201

    update_response = client.patch(
        "/admin/roles/custom_editor",
        headers=csrf_headers(client),
        json={
            "name": "Senior Editor",
            "description": "Updated description.",
            "permission_codes": ["documents:read_all", "documents:correct"],
        },
    )

    assert update_response.status_code == 200
    assert update_response.json() == {
        "code": "custom_editor",
        "name": "Senior Editor",
        "description": "Updated description.",
        "is_system": False,
        "is_active": True,
        "permission_codes": ["documents:correct", "documents:read_all"],
    }
    with Session(engine) as session:
        event = session.scalar(select(AuditEvent).where(AuditEvent.event_type == "role_updated"))
        assert event is not None
        assert event.target_id == uuid5(NAMESPACE_URL, "idpp:role:custom_editor")
        assert event.details == {
            "code": "custom_editor",
            "changes": {
                "name": {"from": "Custom Editor", "to": "Senior Editor"},
                "description": {
                    "from": "Original description.",
                    "to": "Updated description.",
                },
                "permission_codes": {
                    "from": ["documents:read_all"],
                    "to": ["documents:correct", "documents:read_all"],
                },
            },
        }


def test_role_update_validates_permissions_conflicts_and_protects_admin(engine, client) -> None:
    create_test_user(engine, "role-invariant-admin", role=UserRole.ADMIN)
    login(client, "role-invariant-admin")
    for code, name in (("role_one", "Role One"), ("role_two", "Role Two")):
        response = client.post(
            "/admin/roles",
            headers=csrf_headers(client),
            json={"code": code, "name": name, "permission_codes": []},
        )
        assert response.status_code == 201

    unknown_permission_response = client.patch(
        "/admin/roles/role_one",
        headers=csrf_headers(client),
        json={"permission_codes": ["unknown:permission"]},
    )
    manager_permission_response = client.patch(
        "/admin/roles/role_one",
        headers=csrf_headers(client),
        json={"permission_codes": ["roles:manage"]},
    )
    duplicate_name_response = client.patch(
        "/admin/roles/role_one",
        headers=csrf_headers(client),
        json={"name": "Role Two"},
    )
    empty_update_response = client.patch(
        "/admin/roles/role_one",
        headers=csrf_headers(client),
        json={},
    )
    admin_deactivation_response = client.patch(
        "/admin/roles/admin",
        headers=csrf_headers(client),
        json={"is_active": False},
    )
    admin_permission_codes = sorted(
        permission.code.value
        for permission in PERMISSION_CATALOG
        if permission.code is not PermissionCode.ROLES_MANAGE
    )
    admin_permission_response = client.patch(
        "/admin/roles/admin",
        headers=csrf_headers(client),
        json={"permission_codes": admin_permission_codes},
    )

    assert unknown_permission_response.status_code == 422
    assert manager_permission_response.status_code == 422
    assert duplicate_name_response.status_code == 409
    assert empty_update_response.status_code == 422
    assert admin_deactivation_response.status_code == 409
    assert admin_permission_response.status_code == 409
    with Session(engine) as session:
        assert session.get(Role, "role_one").name == "Role One"
        administrator = session.get(Role, "admin")
        assert administrator is not None
        assert administrator.is_active is True
        assert PermissionCode.ROLES_MANAGE.value in {
            permission.code for permission in administrator.permissions
        }


def test_role_deactivation_rejects_active_assignments_and_audits_success(engine, client) -> None:
    create_test_user(engine, "role-deactivate-admin", role=UserRole.ADMIN)
    login(client, "role-deactivate-admin")
    create_response = client.post(
        "/admin/roles",
        headers=csrf_headers(client),
        json={
            "code": "custom_idle",
            "name": "Custom Idle",
            "permission_codes": [],
        },
    )
    assert create_response.status_code == 201
    with Session(engine) as session:
        user = User(
            username="assigned-idle-user",
            username_normalized="assigned-idle-user",
            password_hash=hash_password("correct horse battery staple"),
            role="custom_idle",
            is_active=True,
        )
        session.add(user)
        session.commit()
        user_id = user.id

    conflict_response = client.patch(
        "/admin/roles/custom_idle",
        headers=csrf_headers(client),
        json={"is_active": False},
    )
    assert conflict_response.status_code == 409
    with Session(engine) as session:
        role = session.get(Role, "custom_idle")
        assert role is not None
        assert role.is_active is True
        assigned_user = session.get(User, user_id)
        assert assigned_user is not None
        assigned_user.is_active = False
        session.commit()

    deactivate_response = client.patch(
        "/admin/roles/custom_idle",
        headers=csrf_headers(client),
        json={"is_active": False},
    )

    assert deactivate_response.status_code == 200
    assert deactivate_response.json()["is_active"] is False
    activate_response = client.patch(
        "/admin/roles/custom_idle",
        headers=csrf_headers(client),
        json={"is_active": True},
    )
    assert activate_response.status_code == 200
    assert activate_response.json()["is_active"] is True
    with Session(engine) as session:
        events = session.scalars(select(AuditEvent).where(AuditEvent.target_type == "role")).all()
        assert [event.event_type for event in events].count("role_deactivated") == 1
        assert [event.event_type for event in events].count("role_activated") == 1
        deactivated_event = next(
            event for event in events if event.event_type == "role_deactivated"
        )
        assert deactivated_event.target_id == uuid5(NAMESPACE_URL, "idpp:role:custom_idle")


def test_role_update_requires_admin_permission_and_csrf(engine, client) -> None:
    create_test_user(engine, "role-update-reviewer", role=UserRole.REVIEWER)
    with Session(engine) as session:
        session.add(Role(code="update_target", name="Update Target"))
        session.commit()
    login(client, "role-update-reviewer")

    missing_csrf_response = client.patch(
        "/admin/roles/update_target",
        json={"name": "Changed Target"},
    )
    reviewer_response = client.patch(
        "/admin/roles/update_target",
        headers=csrf_headers(client),
        json={"name": "Changed Target"},
    )

    assert missing_csrf_response.status_code == 403
    assert reviewer_response.status_code == 403
    with Session(engine) as session:
        target = session.get(Role, "update_target")
        assert target is not None
        assert target.name == "Update Target"


def test_admin_can_create_and_update_user_with_active_custom_role(engine, client) -> None:
    create_test_user(engine, "custom-role-admin", role=UserRole.ADMIN)
    login(client, "custom-role-admin")
    create_role_response = client.post(
        "/admin/roles",
        headers=csrf_headers(client),
        json={
            "code": "document_specialist",
            "name": "Document Specialist",
            "permission_codes": ["documents:read_all"],
        },
    )
    assert create_role_response.status_code == 201

    create_user_response = client.post(
        "/admin/users",
        headers=csrf_headers(client),
        json={
            "username": "custom-role-user",
            "role": "document_specialist",
        },
    )
    assert create_user_response.status_code == 201
    assert create_user_response.json()["role"] == "document_specialist"
    assert create_user_response.json()["must_change_password"] is True
    assert len(create_user_response.json()["temporary_password"]) >= 12

    existing_submitter = create_test_user(
        engine,
        "existing-submitter-for-custom-role",
        role=UserRole.SUBMITTER,
    )
    update_user_response = client.patch(
        f"/admin/users/{existing_submitter.id}",
        headers=csrf_headers(client),
        json={"role": "document_specialist"},
    )
    assert update_user_response.status_code == 200
    assert update_user_response.json()["role"] == "document_specialist"


def test_user_assignment_rejects_inactive_or_unknown_custom_role(engine, client) -> None:
    create_test_user(engine, "custom-role-validation-admin", role=UserRole.ADMIN)
    login(client, "custom-role-validation-admin")
    with Session(engine) as session:
        inactive_role = Role(
            code="inactive_custom_role",
            name="Inactive Custom Role",
            is_active=False,
        )
        session.add(inactive_role)
        session.commit()

    inactive_response = client.post(
        "/admin/users",
        headers=csrf_headers(client),
        json={"username": "inactive-role-user", "role": "inactive_custom_role"},
    )
    unknown_response = client.post(
        "/admin/users",
        headers=csrf_headers(client),
        json={"username": "unknown-role-user", "role": "missing_custom_role"},
    )
    inactive_update_response = client.patch(
        f"/admin/users/{create_test_user(engine, 'inactive-role-target').id}",
        headers=csrf_headers(client),
        json={"role": "inactive_custom_role"},
    )

    assert inactive_response.status_code == 422
    assert unknown_response.status_code == 422
    assert inactive_update_response.status_code == 422


def test_reactivating_user_requires_active_role(engine, client) -> None:
    create_test_user(engine, "reactivation-admin", role=UserRole.ADMIN)
    login(client, "reactivation-admin")
    create_role_response = client.post(
        "/admin/roles",
        headers=csrf_headers(client),
        json={
            "code": "deactivated_custom_role",
            "name": "Deactivated Custom Role",
            "permission_codes": ["documents:read_all"],
        },
    )
    assert create_role_response.status_code == 201

    create_user_response = client.post(
        "/admin/users",
        headers=csrf_headers(client),
        json={"username": "deactivated-role-holder", "role": "deactivated_custom_role"},
    )
    assert create_user_response.status_code == 201
    user_id = create_user_response.json()["id"]

    deactivate_user_response = client.patch(
        f"/admin/users/{user_id}",
        headers=csrf_headers(client),
        json={"is_active": False},
    )
    deactivate_role_response = client.patch(
        "/admin/roles/deactivated_custom_role",
        headers=csrf_headers(client),
        json={"is_active": False},
    )
    reactivate_user_response = client.patch(
        f"/admin/users/{user_id}",
        headers=csrf_headers(client),
        json={"is_active": True},
    )

    assert deactivate_user_response.status_code == 200
    assert deactivate_role_response.status_code == 200
    assert reactivate_user_response.status_code == 422
    assert reactivate_user_response.json()["detail"] == "Role is inactive."


def test_user_manager_cannot_grant_roles_with_unheld_permissions(engine, client) -> None:
    _create_role_user(engine, "account-manager", {PermissionCode.USERS_MANAGE})
    with Session(engine) as session:
        manager = session.scalar(select(User).where(User.username == "account-manager"))
        assert manager is not None
        manager_id = manager.id
    login(client, "account-manager")

    promote_response = client.patch(
        f"/admin/users/{manager_id}",
        headers=csrf_headers(client),
        json={"role": "admin"},
    )
    create_admin_response = client.post(
        "/admin/users",
        headers=csrf_headers(client),
        json={
            "username": "escalated-admin",
            "role": "admin",
            "password": "escalated admin password",
        },
    )
    assign_reviewer_response = client.patch(
        f"/admin/users/{create_test_user(engine, 'escalation-target', role=UserRole.SUBMITTER).id}",
        headers=csrf_headers(client),
        json={"role": "reviewer"},
    )
    roles_response = client.get("/admin/roles")

    forbidden_detail = "Cannot assign a role that grants permissions you do not hold."
    assert promote_response.status_code == 403
    assert promote_response.json()["detail"] == forbidden_detail
    assert create_admin_response.status_code == 403
    assert create_admin_response.json()["detail"] == forbidden_detail
    assert assign_reviewer_response.status_code == 403
    assert assign_reviewer_response.json()["detail"] == forbidden_detail
    assert roles_response.status_code == 403
    with Session(engine) as session:
        manager_after = session.get(User, manager_id)
        assert manager_after is not None
        assert role_code(manager_after.role) == "custom_account_manager"
        escalated = session.scalar(
            select(User).where(User.username_normalized == "escalated-admin")
        )
        assert escalated is None


def test_admin_can_still_grant_administrator_role(engine, client) -> None:
    create_test_user(engine, "grant-admin", role=UserRole.ADMIN)
    login(client, "grant-admin")

    create_response = client.post(
        "/admin/users",
        headers=csrf_headers(client),
        json={
            "username": "second-admin",
            "role": "admin",
            "password": "second administrator password",
        },
    )
    assert create_response.status_code == 201
    assert create_response.json()["role"] == "admin"

    target = create_test_user(engine, "promoted-submitter", role=UserRole.SUBMITTER)
    promote_response = client.patch(
        f"/admin/users/{target.id}",
        headers=csrf_headers(client),
        json={"role": "admin"},
    )
    assert promote_response.status_code == 200
    assert promote_response.json()["role"] == "admin"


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

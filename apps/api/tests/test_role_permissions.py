from __future__ import annotations

from pathlib import Path

from alembic import command
from alembic.config import Config
from sqlalchemy import inspect, text
from sqlalchemy.orm import Session

from idpp.models import Role, User, UserRole, role_code
from idpp.permissions import BUILTIN_ROLE_PERMISSION_CODES, PERMISSION_CATALOG
from idpp.security import hash_password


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

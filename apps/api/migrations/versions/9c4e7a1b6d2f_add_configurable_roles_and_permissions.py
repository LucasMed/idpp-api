"""Add configurable roles and permission catalog

Revision ID: 9c4e7a1b6d2f
Revises: d2f8c4a9e1b3
Create Date: 2026-12-12
"""

from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op

revision: str = "9c4e7a1b6d2f"
down_revision: str | None = "d2f8c4a9e1b3"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


PERMISSIONS = (
    ("roles:manage", "Manage roles", "Create and manage roles."),
    ("users:read", "Read users", "View user accounts."),
    ("users:manage", "Manage users", "Create and manage user accounts."),
    ("audit:read", "Read audit log", "View administrative audit events."),
    ("documents:upload", "Upload documents", "Upload documents for processing."),
    ("documents:read_all", "Read all documents", "List and read any document."),
    ("documents:read_own", "Read own documents", "Read documents submitted by the current user."),
    ("documents:correct", "Correct documents", "Correct extracted document fields."),
    ("processing_runs:read", "Read processing runs", "Read processing run details."),
    ("processing_runs:verify", "Verify processing runs", "Verify processing run integrity."),
    ("processing_issues:read", "Read processing issues", "View processing issues."),
    ("intake_attempts:read_all", "Read all intake attempts", "View intake attempts for all users."),
    (
        "intake_attempts:read_own",
        "Read own intake attempts",
        "View intake attempts submitted by the current user.",
    ),
    ("review_cases:read", "Read review cases", "View the review queue and review case details."),
    ("review_cases:assign", "Assign review cases", "Assign review cases to the current reviewer."),
    ("review_cases:resolve", "Resolve review cases", "Resolve review cases."),
    ("review_cases:reopen", "Reopen review cases", "Reopen resolved review cases."),
    ("review_cases:cancel", "Cancel review cases", "Cancel review cases."),
)

ADMIN_PERMISSIONS = tuple(permission[0] for permission in PERMISSIONS)
REVIEWER_PERMISSIONS = (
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
)
SUBMITTER_PERMISSIONS = (
    "documents:upload",
    "documents:read_own",
    "processing_runs:read",
    "processing_runs:verify",
    "intake_attempts:read_own",
)


def upgrade() -> None:
    op.create_table(
        "roles",
        sa.Column("code", sa.String(length=64), nullable=False),
        sa.Column("name", sa.String(length=120), nullable=False),
        sa.Column("description", sa.Text(), nullable=True),
        sa.Column("is_system", sa.Boolean(), nullable=False),
        sa.Column("is_active", sa.Boolean(), nullable=False),
        sa.Column(
            "created_at",
            sa.DateTime(timezone=True),
            server_default=sa.text("now()"),
            nullable=False,
        ),
        sa.Column(
            "updated_at",
            sa.DateTime(timezone=True),
            server_default=sa.text("now()"),
            nullable=False,
        ),
        sa.CheckConstraint("length(code) BETWEEN 1 AND 64", name="ck_roles_code_length"),
        sa.PrimaryKeyConstraint("code"),
        sa.UniqueConstraint("name", name="uq_roles_name"),
    )
    op.create_table(
        "permissions",
        sa.Column("code", sa.String(length=80), nullable=False),
        sa.Column("name", sa.String(length=120), nullable=False),
        sa.Column("description", sa.Text(), nullable=False),
        sa.CheckConstraint(
            "length(code) BETWEEN 1 AND 80",
            name="ck_permissions_code_length",
        ),
        sa.PrimaryKeyConstraint("code"),
        sa.UniqueConstraint("name"),
    )
    op.create_table(
        "role_permissions",
        sa.Column("role_code", sa.String(length=64), nullable=False),
        sa.Column("permission_code", sa.String(length=80), nullable=False),
        sa.ForeignKeyConstraint(["permission_code"], ["permissions.code"], ondelete="RESTRICT"),
        sa.ForeignKeyConstraint(["role_code"], ["roles.code"], ondelete="CASCADE"),
        sa.PrimaryKeyConstraint("role_code", "permission_code"),
    )

    permission_table = sa.table(
        "permissions",
        sa.column("code", sa.String()),
        sa.column("name", sa.String()),
        sa.column("description", sa.Text()),
    )
    op.bulk_insert(
        permission_table,
        [
            {"code": code, "name": name, "description": description}
            for code, name, description in PERMISSIONS
        ],
    )

    role_table = sa.table(
        "roles",
        sa.column("code", sa.String()),
        sa.column("name", sa.String()),
        sa.column("description", sa.Text()),
        sa.column("is_system", sa.Boolean()),
        sa.column("is_active", sa.Boolean()),
    )
    op.bulk_insert(
        role_table,
        [
            {
                "code": "admin",
                "name": "Administrator",
                "description": "Full platform access.",
                "is_system": True,
                "is_active": True,
            },
            {
                "code": "reviewer",
                "name": "Reviewer",
                "description": "Review and correct document processing results.",
                "is_system": True,
                "is_active": True,
            },
            {
                "code": "submitter",
                "name": "Submitter",
                "description": "Submit documents and view own intake attempts.",
                "is_system": True,
                "is_active": True,
            },
        ],
    )

    role_permission_table = sa.table(
        "role_permissions",
        sa.column("role_code", sa.String()),
        sa.column("permission_code", sa.String()),
    )
    op.bulk_insert(
        role_permission_table,
        [
            {"role_code": role_code, "permission_code": permission_code}
            for role_code, permission_codes in (
                ("admin", ADMIN_PERMISSIONS),
                ("reviewer", REVIEWER_PERMISSIONS),
                ("submitter", SUBMITTER_PERMISSIONS),
            )
            for permission_code in permission_codes
        ],
    )

    op.drop_constraint("user_role", "users", type_="check")
    op.alter_column(
        "users",
        "role",
        existing_type=sa.String(length=32),
        type_=sa.String(length=64),
        existing_nullable=False,
    )
    op.create_foreign_key(
        "fk_users_role_roles",
        "users",
        "roles",
        ["role"],
        ["code"],
        ondelete="RESTRICT",
    )


def downgrade() -> None:
    bind = op.get_bind()
    custom_roles_assigned = bind.scalar(
        sa.text("SELECT count(*) FROM users WHERE role NOT IN ('admin', 'reviewer', 'submitter')")
    )
    if custom_roles_assigned:
        raise RuntimeError("Cannot downgrade while users are assigned to custom roles.")

    op.drop_constraint("fk_users_role_roles", "users", type_="foreignkey")
    op.alter_column(
        "users",
        "role",
        existing_type=sa.String(length=64),
        type_=sa.String(length=32),
        existing_nullable=False,
    )
    op.create_check_constraint(
        "user_role",
        "users",
        "role IN ('admin', 'reviewer', 'submitter')",
    )
    op.drop_table("role_permissions")
    op.drop_table("roles")
    op.drop_table("permissions")

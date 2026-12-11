"""Add submitter role, intake attempts, processing issues, and review cases

Revision ID: f4a9c1d7b2e6
Revises: e1a7c3f9d2b4
Create Date: 2026-12-09
"""

from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op

revision: str = "f4a9c1d7b2e6"
down_revision: str | None = "e1a7c3f9d2b4"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def upgrade() -> None:
    op.drop_constraint("user_role", "users", type_="check")
    op.alter_column(
        "users",
        "role",
        existing_type=sa.String(length=8),
        type_=sa.String(length=32),
        existing_nullable=False,
    )
    op.create_check_constraint(
        "user_role",
        "users",
        "role IN ('admin', 'reviewer', 'submitter')",
    )

    op.create_table(
        "intake_attempts",
        sa.Column("id", sa.UUID(), nullable=False),
        sa.Column("submitted_by_user_id", sa.UUID(), nullable=False),
        sa.Column("document_id", sa.UUID(), nullable=True),
        sa.Column(
            "channel",
            sa.Enum("web", "mobile", "api", name="intake_channel", native_enum=False),
            nullable=False,
        ),
        sa.Column(
            "status",
            sa.Enum(
                "pending",
                "accepted",
                "rejected",
                "failed",
                name="intake_attempt_status",
                native_enum=False,
            ),
            nullable=False,
        ),
        sa.Column(
            "failed_stage",
            sa.Enum(
                "receive",
                "validate",
                "store",
                "extract",
                "invoice_extract",
                "validate_invoice",
                "persist",
                name="intake_stage",
                native_enum=False,
            ),
            nullable=True,
        ),
        sa.Column("error_code", sa.String(length=60), nullable=True),
        sa.Column("display_message", sa.Text(), nullable=True),
        sa.Column("retryable", sa.Boolean(), nullable=False),
        sa.Column("original_filename", sa.Text(), nullable=True),
        sa.Column(
            "created_at",
            sa.DateTime(timezone=True),
            server_default=sa.text("now()"),
            nullable=False,
        ),
        sa.Column("completed_at", sa.DateTime(timezone=True), nullable=True),
        sa.CheckConstraint(
            "status IN ('pending', 'accepted', 'rejected', 'failed')",
            name="ck_intake_attempts_status",
        ),
        sa.CheckConstraint(
            "channel IN ('web', 'mobile', 'api')",
            name="ck_intake_attempts_channel",
        ),
        sa.CheckConstraint(
            "failed_stage IS NULL OR failed_stage IN ('receive', 'validate', 'store', "
            "'extract', 'invoice_extract', 'validate_invoice', 'persist')",
            name="ck_intake_attempts_failed_stage",
        ),
        sa.CheckConstraint(
            "(status = 'accepted' AND document_id IS NOT NULL AND failed_stage IS NULL) "
            "OR (status <> 'accepted' AND document_id IS NULL)",
            name="ck_intake_attempts_accepted_document",
        ),
        sa.ForeignKeyConstraint(["submitted_by_user_id"], ["users.id"], ondelete="RESTRICT"),
        sa.ForeignKeyConstraint(["document_id"], ["documents.id"], ondelete="RESTRICT"),
        sa.PrimaryKeyConstraint("id"),
    )
    op.create_index(
        "ix_intake_attempts_submitter_created_at",
        "intake_attempts",
        ["submitted_by_user_id", "created_at"],
        unique=False,
    )
    op.create_index(
        "ix_intake_attempts_status_created_at",
        "intake_attempts",
        ["status", "created_at"],
        unique=False,
    )

    op.create_table(
        "processing_issues",
        sa.Column("id", sa.UUID(), nullable=False),
        sa.Column("processing_run_id", sa.UUID(), nullable=False),
        sa.Column(
            "stage",
            sa.Enum(
                "intake",
                "text_extraction",
                "ocr",
                "invoice_extraction",
                "validation",
                "persistence",
                name="processing_issue_stage",
                native_enum=False,
            ),
            nullable=False,
        ),
        sa.Column(
            "severity",
            sa.Enum(
                "info",
                "warning",
                "error",
                name="processing_issue_severity",
                native_enum=False,
            ),
            nullable=False,
        ),
        sa.Column("code", sa.String(length=60), nullable=False),
        sa.Column("message", sa.Text(), nullable=True),
        sa.Column("retryable", sa.Boolean(), nullable=False),
        sa.Column(
            "created_at",
            sa.DateTime(timezone=True),
            server_default=sa.text("now()"),
            nullable=False,
        ),
        sa.CheckConstraint(
            "stage IN ('intake', 'text_extraction', 'ocr', 'invoice_extraction', "
            "'validation', 'persistence')",
            name="ck_processing_issues_stage",
        ),
        sa.CheckConstraint(
            "severity IN ('info', 'warning', 'error')",
            name="ck_processing_issues_severity",
        ),
        sa.ForeignKeyConstraint(["processing_run_id"], ["processing_runs.id"], ondelete="RESTRICT"),
        sa.PrimaryKeyConstraint("id"),
    )
    op.create_index(
        "ix_processing_issues_run_created_at",
        "processing_issues",
        ["processing_run_id", "created_at"],
        unique=False,
    )

    op.create_table(
        "review_cases",
        sa.Column("id", sa.UUID(), nullable=False),
        sa.Column("processing_run_id", sa.UUID(), nullable=False),
        sa.Column(
            "status",
            sa.Enum(
                "open",
                "in_review",
                "resolved",
                "cancelled",
                name="review_case_status",
                native_enum=False,
            ),
            nullable=False,
        ),
        sa.Column(
            "priority",
            sa.Enum("low", "normal", "high", name="review_priority", native_enum=False),
            nullable=False,
        ),
        sa.Column("assigned_reviewer_user_id", sa.UUID(), nullable=True),
        sa.Column("resolution_code", sa.String(length=60), nullable=True),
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
        sa.Column("resolved_at", sa.DateTime(timezone=True), nullable=True),
        sa.CheckConstraint(
            "status IN ('open', 'in_review', 'resolved', 'cancelled')",
            name="ck_review_cases_status",
        ),
        sa.CheckConstraint(
            "priority IN ('low', 'normal', 'high')",
            name="ck_review_cases_priority",
        ),
        sa.CheckConstraint(
            "(status = 'resolved' AND resolved_at IS NOT NULL) "
            "OR (status <> 'resolved' AND resolved_at IS NULL)",
            name="ck_review_cases_resolved_timestamp",
        ),
        sa.ForeignKeyConstraint(["processing_run_id"], ["processing_runs.id"], ondelete="RESTRICT"),
        sa.ForeignKeyConstraint(["assigned_reviewer_user_id"], ["users.id"], ondelete="RESTRICT"),
        sa.PrimaryKeyConstraint("id"),
        sa.UniqueConstraint("processing_run_id", name="uq_review_cases_run"),
    )
    op.create_index(
        "ix_review_cases_status_priority_created_at",
        "review_cases",
        ["status", "priority", "created_at"],
        unique=False,
    )
    op.create_index(
        "ix_review_cases_assignee_status",
        "review_cases",
        ["assigned_reviewer_user_id", "status"],
        unique=False,
    )


def downgrade() -> None:
    op.drop_index("ix_review_cases_assignee_status", table_name="review_cases")
    op.drop_index("ix_review_cases_status_priority_created_at", table_name="review_cases")
    op.drop_table("review_cases")
    op.drop_index("ix_processing_issues_run_created_at", table_name="processing_issues")
    op.drop_table("processing_issues")
    op.drop_index("ix_intake_attempts_status_created_at", table_name="intake_attempts")
    op.drop_index("ix_intake_attempts_submitter_created_at", table_name="intake_attempts")
    op.drop_table("intake_attempts")
    op.drop_constraint("user_role", "users", type_="check")
    op.alter_column(
        "users",
        "role",
        existing_type=sa.String(length=32),
        type_=sa.String(length=8),
        existing_nullable=False,
    )
    op.create_check_constraint(
        "user_role",
        "users",
        "role IN ('admin', 'reviewer')",
    )

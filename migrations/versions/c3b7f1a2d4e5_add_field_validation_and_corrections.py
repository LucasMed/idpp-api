"""Add extracted fields, taxes, and validation results

Revision ID: c3b7f1a2d4e5
Revises: 8d4a9b5b2a1c
Create Date: 2026-12-05
"""

from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op
from sqlalchemy.dialects import postgresql

revision: str = "c3b7f1a2d4e5"
down_revision: str | None = "8d4a9b5b2a1c"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def upgrade() -> None:
    op.create_table(
        "extracted_fields",
        sa.Column("id", sa.UUID(), nullable=False),
        sa.Column("processing_run_id", sa.UUID(), nullable=False),
        sa.Column("field_name", sa.String(length=40), nullable=False),
        sa.Column("raw_value", sa.Text(), nullable=True),
        sa.Column("validated_value", sa.Text(), nullable=True),
        sa.Column("state", sa.String(length=20), nullable=False),
        sa.Column("reason_code", sa.String(length=60), nullable=True),
        sa.Column(
            "evidence_refs",
            postgresql.JSONB(astext_type=sa.Text()).with_variant(sa.JSON(), "sqlite"),
            nullable=False,
        ),
        sa.Column("source", sa.String(length=20), nullable=False),
        sa.Column(
            "created_at",
            sa.DateTime(timezone=True),
            server_default=sa.text("now()"),
            nullable=False,
        ),
        sa.CheckConstraint(
            "state IN ('accepted', 'needs_review', 'not_found')",
            name="ck_extracted_fields_state",
        ),
        sa.CheckConstraint(
            "source IN ('provider', 'human')",
            name="ck_extracted_fields_source",
        ),
        sa.ForeignKeyConstraint(["processing_run_id"], ["processing_runs.id"], ondelete="RESTRICT"),
        sa.PrimaryKeyConstraint("id"),
        sa.UniqueConstraint(
            "processing_run_id",
            "field_name",
            name="uq_extracted_fields_run_name",
        ),
    )
    op.create_index(
        "ix_extracted_fields_run_state",
        "extracted_fields",
        ["processing_run_id", "state"],
        unique=False,
    )
    op.create_table(
        "extracted_taxes",
        sa.Column("id", sa.UUID(), nullable=False),
        sa.Column("processing_run_id", sa.UUID(), nullable=False),
        sa.Column("tax_index", sa.Integer(), nullable=False),
        sa.Column("tax_label", sa.Text(), nullable=False),
        sa.Column("taxable_base", sa.Text(), nullable=True),
        sa.Column("rate", sa.String(length=40), nullable=True),
        sa.Column("amount", sa.Text(), nullable=False),
        sa.Column("validated_amount", sa.Text(), nullable=True),
        sa.Column("state", sa.String(length=20), nullable=False),
        sa.Column("reason_code", sa.String(length=60), nullable=True),
        sa.Column(
            "evidence_refs",
            postgresql.JSONB(astext_type=sa.Text()).with_variant(sa.JSON(), "sqlite"),
            nullable=False,
        ),
        sa.Column("source", sa.String(length=20), nullable=False),
        sa.Column(
            "created_at",
            sa.DateTime(timezone=True),
            server_default=sa.text("now()"),
            nullable=False,
        ),
        sa.CheckConstraint("tax_index >= 0", name="ck_extracted_taxes_nonnegative_index"),
        sa.CheckConstraint(
            "state IN ('accepted', 'needs_review', 'not_found')",
            name="ck_extracted_taxes_state",
        ),
        sa.CheckConstraint(
            "source IN ('provider', 'human')",
            name="ck_extracted_taxes_source",
        ),
        sa.ForeignKeyConstraint(["processing_run_id"], ["processing_runs.id"], ondelete="RESTRICT"),
        sa.PrimaryKeyConstraint("id"),
        sa.UniqueConstraint(
            "processing_run_id",
            "tax_index",
            name="uq_extracted_taxes_run_index",
        ),
    )
    op.create_table(
        "validation_results",
        sa.Column("id", sa.UUID(), nullable=False),
        sa.Column("processing_run_id", sa.UUID(), nullable=False),
        sa.Column("outcome", sa.String(length=20), nullable=False),
        sa.Column("issue_reason_code", sa.String(length=60), nullable=True),
        sa.Column("validation_version", sa.String(length=120), nullable=False),
        sa.Column("manifest_version", sa.String(length=120), nullable=False),
        sa.Column(
            "details",
            postgresql.JSONB(astext_type=sa.Text()).with_variant(sa.JSON(), "sqlite"),
            nullable=False,
        ),
        sa.Column(
            "created_at",
            sa.DateTime(timezone=True),
            server_default=sa.text("now()"),
            nullable=False,
        ),
        sa.CheckConstraint(
            "outcome IN ('completed', 'needs_review')",
            name="ck_validation_results_outcome",
        ),
        sa.ForeignKeyConstraint(["processing_run_id"], ["processing_runs.id"], ondelete="RESTRICT"),
        sa.PrimaryKeyConstraint("id"),
        sa.UniqueConstraint(
            "processing_run_id",
            name="uq_validation_results_run",
        ),
    )


def downgrade() -> None:
    op.drop_table("validation_results")
    op.drop_table("extracted_taxes")
    op.drop_index("ix_extracted_fields_run_state", table_name="extracted_fields")
    op.drop_table("extracted_fields")

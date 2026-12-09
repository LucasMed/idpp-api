"""Anchor review cases to documents and track the current run

Revision ID: a1c7e5d93f20
Revises: f4a9c1d7b2e6
Create Date: 2026-12-09
"""

from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op

revision: str = "a1c7e5d93f20"
down_revision: str | None = "f4a9c1d7b2e6"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def upgrade() -> None:
    op.add_column("review_cases", sa.Column("document_id", sa.UUID(), nullable=True))
    op.add_column("review_cases", sa.Column("current_run_id", sa.UUID(), nullable=True))

    op.execute(
        """
        UPDATE review_cases
        SET document_id = processing_runs.document_id,
            current_run_id = review_cases.processing_run_id
        FROM processing_runs
        WHERE processing_runs.id = review_cases.processing_run_id
        """
    )
    # One case per document: keep the newest case and drop older duplicates.
    op.execute(
        """
        DELETE FROM review_cases
        WHERE id NOT IN (
            SELECT DISTINCT ON (document_id) id
            FROM review_cases
            ORDER BY document_id, created_at DESC, id
        )
        """
    )

    op.alter_column("review_cases", "document_id", nullable=False)
    op.alter_column("review_cases", "current_run_id", nullable=False)

    op.drop_constraint("uq_review_cases_run", "review_cases", type_="unique")
    op.create_unique_constraint("uq_review_cases_document", "review_cases", ["document_id"])
    op.create_foreign_key(
        "fk_review_cases_document",
        "review_cases",
        "documents",
        ["document_id"],
        ["id"],
        ondelete="RESTRICT",
    )
    op.create_foreign_key(
        "fk_review_cases_current_run",
        "review_cases",
        "processing_runs",
        ["current_run_id"],
        ["id"],
        ondelete="RESTRICT",
    )
    op.drop_column("review_cases", "processing_run_id")


def downgrade() -> None:
    op.add_column("review_cases", sa.Column("processing_run_id", sa.UUID(), nullable=True))
    op.execute("UPDATE review_cases SET processing_run_id = current_run_id")
    op.alter_column("review_cases", "processing_run_id", nullable=False)
    op.create_foreign_key(
        "fk_review_cases_processing_run",
        "review_cases",
        "processing_runs",
        ["processing_run_id"],
        ["id"],
        ondelete="RESTRICT",
    )
    op.drop_constraint("fk_review_cases_current_run", "review_cases", type_="foreignkey")
    op.drop_constraint("fk_review_cases_document", "review_cases", type_="foreignkey")
    op.drop_constraint("uq_review_cases_document", "review_cases", type_="unique")
    op.create_unique_constraint("uq_review_cases_run", "review_cases", ["processing_run_id"])
    op.drop_column("review_cases", "current_run_id")
    op.drop_column("review_cases", "document_id")

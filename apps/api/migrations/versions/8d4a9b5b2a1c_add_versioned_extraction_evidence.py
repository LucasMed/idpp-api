"""Add versioned extraction pages and evidence

Revision ID: 8d4a9b5b2a1c
Revises: a47c9ebefda8
Create Date: 2026-12-04
"""

from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op

revision: str = "8d4a9b5b2a1c"
down_revision: str | None = "a47c9ebefda8"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def upgrade() -> None:
    op.create_table(
        "extracted_pages",
        sa.Column("id", sa.UUID(), nullable=False),
        sa.Column("processing_run_id", sa.UUID(), nullable=False),
        sa.Column("page_number", sa.Integer(), nullable=False),
        sa.Column("text", sa.Text(), nullable=False),
        sa.Column("method", sa.String(length=32), nullable=False),
        sa.Column("engine", sa.String(length=80), nullable=False),
        sa.Column("engine_version", sa.String(length=120), nullable=False),
        sa.CheckConstraint("page_number > 0", name="ck_extracted_pages_positive_page"),
        sa.CheckConstraint(
            "method IN ('pdf_text', 'ocr')",
            name="ck_extracted_pages_method",
        ),
        sa.ForeignKeyConstraint(
            ["processing_run_id"],
            ["processing_runs.id"],
            ondelete="RESTRICT",
        ),
        sa.PrimaryKeyConstraint("id"),
        sa.UniqueConstraint(
            "id",
            "processing_run_id",
            name="uq_extracted_pages_id_run",
        ),
        sa.UniqueConstraint(
            "processing_run_id",
            "page_number",
            name="uq_extracted_pages_run_page",
        ),
    )
    op.create_index(
        "ix_extracted_pages_run_page",
        "extracted_pages",
        ["processing_run_id", "page_number"],
        unique=False,
    )
    op.create_table(
        "evidence_fragments",
        sa.Column("id", sa.UUID(), nullable=False),
        sa.Column("processing_run_id", sa.UUID(), nullable=False),
        sa.Column("extracted_page_id", sa.UUID(), nullable=False),
        sa.Column("fragment_index", sa.Integer(), nullable=False),
        sa.Column("source_text", sa.Text(), nullable=False),
        sa.Column("method", sa.String(length=32), nullable=False),
        sa.Column("bbox_left", sa.Float(), nullable=True),
        sa.Column("bbox_top", sa.Float(), nullable=True),
        sa.Column("bbox_width", sa.Float(), nullable=True),
        sa.Column("bbox_height", sa.Float(), nullable=True),
        sa.Column("confidence", sa.Float(), nullable=True),
        sa.CheckConstraint(
            "fragment_index >= 0",
            name="ck_evidence_fragments_nonnegative_index",
        ),
        sa.CheckConstraint(
            "method IN ('pdf_text', 'ocr')",
            name="ck_evidence_fragments_method",
        ),
        sa.CheckConstraint(
            "(bbox_left IS NULL AND bbox_top IS NULL AND bbox_width IS NULL "
            "AND bbox_height IS NULL) OR "
            "(bbox_left IS NOT NULL AND bbox_top IS NOT NULL AND bbox_width IS NOT NULL "
            "AND bbox_height IS NOT NULL AND bbox_left >= 0 AND bbox_top >= 0 "
            "AND bbox_width > 0 AND bbox_height > 0 "
            "AND bbox_left + bbox_width <= 1 AND bbox_top + bbox_height <= 1)",
            name="ck_evidence_fragments_normalized_coordinates",
        ),
        sa.CheckConstraint(
            "confidence IS NULL OR (confidence >= 0 AND confidence <= 1)",
            name="ck_evidence_fragments_confidence_range",
        ),
        sa.ForeignKeyConstraint(
            ["processing_run_id"],
            ["processing_runs.id"],
            ondelete="RESTRICT",
        ),
        sa.ForeignKeyConstraint(
            ["extracted_page_id", "processing_run_id"],
            ["extracted_pages.id", "extracted_pages.processing_run_id"],
            ondelete="RESTRICT",
            name="fk_evidence_fragments_page_run",
        ),
        sa.PrimaryKeyConstraint("id"),
        sa.UniqueConstraint(
            "processing_run_id",
            "extracted_page_id",
            "fragment_index",
            name="uq_evidence_fragments_page_index",
        ),
    )
    op.create_index(
        "ix_evidence_fragments_run_page",
        "evidence_fragments",
        ["processing_run_id", "extracted_page_id", "fragment_index"],
        unique=False,
    )


def downgrade() -> None:
    op.drop_index(
        "ix_evidence_fragments_run_page",
        table_name="evidence_fragments",
    )
    op.drop_table("evidence_fragments")
    op.drop_index(
        "ix_extracted_pages_run_page",
        table_name="extracted_pages",
    )
    op.drop_table("extracted_pages")

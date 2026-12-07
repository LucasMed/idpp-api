"""Allow derived_accepted as an extracted field source

Revision ID: e1a7c3f9d2b4
Revises: c3b7f1a2d4e5
Create Date: 2026-12-07
"""

from collections.abc import Sequence

from alembic import op

revision: str = "e1a7c3f9d2b4"
down_revision: str | None = "c3b7f1a2d4e5"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def upgrade() -> None:
    op.drop_constraint("ck_extracted_fields_source", "extracted_fields", type_="check")
    op.create_check_constraint(
        "ck_extracted_fields_source",
        "extracted_fields",
        "source IN ('provider', 'human', 'derived_accepted')",
    )


def downgrade() -> None:
    op.drop_constraint("ck_extracted_fields_source", "extracted_fields", type_="check")
    op.create_check_constraint(
        "ck_extracted_fields_source",
        "extracted_fields",
        "source IN ('provider', 'human')",
    )

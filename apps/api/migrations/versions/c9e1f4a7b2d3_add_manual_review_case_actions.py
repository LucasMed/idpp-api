"""Add manual review case resolution and reopen details

Revision ID: c9e1f4a7b2d3
Revises: a1c7e5d93f20
Create Date: 2026-12-11
"""

from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op

revision: str = "c9e1f4a7b2d3"
down_revision: str | None = "a1c7e5d93f20"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def upgrade() -> None:
    op.add_column("review_cases", sa.Column("resolution_note", sa.Text(), nullable=True))
    op.add_column("review_cases", sa.Column("reopen_reason", sa.String(length=60), nullable=True))
    op.add_column("review_cases", sa.Column("reopen_note", sa.Text(), nullable=True))


def downgrade() -> None:
    op.drop_column("review_cases", "reopen_note")
    op.drop_column("review_cases", "reopen_reason")
    op.drop_column("review_cases", "resolution_note")

"""Add device bearer sessions and rotating refresh tokens

Revision ID: b7d3f9a1c2e4
Revises: 9c4e7a1b6d2f
Create Date: 2026-12-17
"""

from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op

revision: str = "b7d3f9a1c2e4"
down_revision: str | None = "9c4e7a1b6d2f"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def upgrade() -> None:
    op.add_column(
        "auth_sessions",
        sa.Column("session_type", sa.String(length=16), nullable=False, server_default="cookie"),
    )
    op.alter_column("auth_sessions", "session_type", server_default=None)
    op.create_check_constraint(
        "ck_auth_sessions_session_type",
        "auth_sessions",
        "session_type IN ('cookie', 'device')",
    )

    op.create_table(
        "device_refresh_tokens",
        sa.Column("id", sa.UUID(), nullable=False),
        sa.Column("session_id", sa.UUID(), nullable=False),
        sa.Column("token_hash", sa.String(length=64), nullable=False),
        sa.Column(
            "created_at",
            sa.DateTime(timezone=True),
            server_default=sa.text("now()"),
            nullable=False,
        ),
        sa.Column("expires_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("rotated_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column("revoked_at", sa.DateTime(timezone=True), nullable=True),
        sa.CheckConstraint(
            "length(token_hash) = 64",
            name="ck_device_refresh_tokens_token_hash_length",
        ),
        sa.ForeignKeyConstraint(["session_id"], ["auth_sessions.id"], ondelete="CASCADE"),
        sa.PrimaryKeyConstraint("id"),
        sa.UniqueConstraint("token_hash"),
    )
    op.create_index(
        "ix_device_refresh_tokens_session_id",
        "device_refresh_tokens",
        ["session_id"],
        unique=False,
    )

    op.create_table(
        "device_login_attempts",
        sa.Column("username_normalized", sa.String(length=120), nullable=False),
        sa.Column("failed_attempts", sa.Integer(), nullable=False),
        sa.Column("window_started_at", sa.DateTime(timezone=True), nullable=False),
        sa.CheckConstraint(
            "failed_attempts > 0",
            name="ck_device_login_attempts_positive",
        ),
        sa.CheckConstraint(
            "length(username_normalized) BETWEEN 1 AND 120",
            name="ck_device_login_attempts_username_length",
        ),
        sa.PrimaryKeyConstraint("username_normalized"),
    )


def downgrade() -> None:
    op.drop_table("device_login_attempts")
    op.drop_index("ix_device_refresh_tokens_session_id", table_name="device_refresh_tokens")
    op.drop_table("device_refresh_tokens")
    op.drop_constraint("ck_auth_sessions_session_type", "auth_sessions", type_="check")
    op.drop_column("auth_sessions", "session_type")

"""Shared authentication rate limits."""

import sqlalchemy as sa

from alembic import op

revision = "0004"
down_revision = "0003"
branch_labels = None
depends_on = None


def upgrade():
    op.create_table(
        "auth_windows",
        sa.Column("key", sa.String(64), primary_key=True),
        sa.Column("minute", sa.BigInteger(), nullable=False),
        sa.Column("count", sa.Integer(), nullable=False),
    )
    op.create_index("ix_auth_windows_minute", "auth_windows", ["minute"])


def downgrade():
    op.drop_index("ix_auth_windows_minute", table_name="auth_windows")
    op.drop_table("auth_windows")

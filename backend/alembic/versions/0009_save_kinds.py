"""Distinguish automatic saves from author checkpoints without removing revisions."""

import sqlalchemy as sa

from alembic import op

revision = "0009"
down_revision = "0008"
branch_labels = None
depends_on = None


def upgrade():
    op.add_column(
        "chapter_versions",
        sa.Column("save_kind", sa.String(12), nullable=False, server_default="manual"),
    )


def downgrade():
    op.drop_column("chapter_versions", "save_kind")

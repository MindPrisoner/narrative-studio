"""Store author-selected context for AI runs."""

import sqlalchemy as sa

from alembic import op

revision = "0010"
down_revision = "0009"
branch_labels = None
depends_on = None


def upgrade():
    op.add_column("ai_runs", sa.Column("context_selection", sa.JSON(), nullable=True))


def downgrade():
    op.drop_column("ai_runs", "context_selection")

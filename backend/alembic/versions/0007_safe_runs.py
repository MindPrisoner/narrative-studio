"""Store selection, execution metadata and idempotency keys."""

import sqlalchemy as sa

from alembic import op

revision = "0007"
down_revision = "0006"
branch_labels = None
depends_on = None


def upgrade():
    op.add_column("ai_runs", sa.Column("selection", sa.Text(), nullable=True))
    op.add_column("ai_runs", sa.Column("execution", sa.JSON(), nullable=True))
    op.add_column("ai_runs", sa.Column("request_key", sa.String(80), nullable=True))
    op.create_unique_constraint("uq_ai_run_request", "ai_runs", ["work_id", "request_key"])


def downgrade():
    op.drop_constraint("uq_ai_run_request", "ai_runs", type_="unique")
    for name in ("request_key", "execution", "selection"):
        op.drop_column("ai_runs", name)

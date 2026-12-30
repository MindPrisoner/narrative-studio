"""Index chapter substring search."""

from alembic import op

revision = "0003"
down_revision = "0002"
branch_labels = None
depends_on = None


def upgrade():
    for field in ("title", "outline", "plain_text"):
        op.execute(
            f"CREATE INDEX ix_chapters_{field}_trgm ON chapters USING gin ({field} gin_trgm_ops)"
        )


def downgrade():
    for field in ("title", "outline", "plain_text"):
        op.drop_index(f"ix_chapters_{field}_trgm", table_name="chapters")

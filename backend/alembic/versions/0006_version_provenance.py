"""Record approved AI contributions to chapter versions."""

import sqlalchemy as sa

from alembic import op

revision = "0006"
down_revision = "0005"
branch_labels = None
depends_on = None


def upgrade():
    op.add_column("chapter_versions", sa.Column("generated_by_run_id", sa.Integer(), nullable=True))
    op.create_foreign_key(
        "fk_chapter_versions_generated_run",
        "chapter_versions",
        "ai_runs",
        ["generated_by_run_id"],
        ["id"],
        ondelete="SET NULL",
    )


def downgrade():
    op.drop_constraint("fk_chapter_versions_generated_run", "chapter_versions", type_="foreignkey")
    op.drop_column("chapter_versions", "generated_by_run_id")

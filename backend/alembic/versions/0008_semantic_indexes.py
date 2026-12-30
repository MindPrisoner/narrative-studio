"""Versioned work-scoped semantic indexes."""

import sqlalchemy as sa
from pgvector.sqlalchemy import Vector

from alembic import op

revision = "0008"
down_revision = "0007"
branch_labels = None
depends_on = None


def upgrade():
    op.add_column("ai_chunks", sa.Column("source_hash", sa.String(64), nullable=True))
    op.create_table(
        "semantic_indexes",
        sa.Column("id", sa.Integer(), primary_key=True),
        sa.Column(
            "work_id", sa.Integer(), sa.ForeignKey("works.id", ondelete="CASCADE"), nullable=False
        ),
        sa.Column("identity", sa.String(64), nullable=False),
        sa.Column("model", sa.Text(), nullable=False),
        sa.Column("revision", sa.Text(), nullable=False),
        sa.Column("chunking", sa.String(40), nullable=False),
        sa.Column("dimension", sa.Integer()),
        sa.Column("status", sa.String(20), nullable=False),
        sa.Column("lease", sa.String(80)),
        sa.Column("lease_until", sa.DateTime(timezone=True)),
        sa.Column("error", sa.Text()),
        sa.Column(
            "created_at", sa.DateTime(timezone=True), server_default=sa.func.now(), nullable=False
        ),
    )
    op.create_index("ix_semantic_indexes_work", "semantic_indexes", ["work_id", "identity"])
    op.create_table(
        "semantic_vectors",
        sa.Column(
            "index_id",
            sa.Integer(),
            sa.ForeignKey("semantic_indexes.id", ondelete="CASCADE"),
            primary_key=True,
        ),
        sa.Column(
            "chunk_id",
            sa.Integer(),
            sa.ForeignKey("ai_chunks.id", ondelete="CASCADE"),
            primary_key=True,
        ),
        sa.Column("source_hash", sa.String(64), nullable=False),
        sa.Column("vector", Vector(), nullable=False),
    )


def downgrade():
    op.drop_table("semantic_vectors")
    op.drop_table("semantic_indexes")
    op.drop_column("ai_chunks", "source_hash")

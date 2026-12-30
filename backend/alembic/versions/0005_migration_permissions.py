"""Protect migration history from the application role."""

from alembic import op

revision = "0005"
down_revision = "0004"
branch_labels = None
depends_on = None


def upgrade():
    op.execute("""
        DO $$
        BEGIN
            IF EXISTS (SELECT 1 FROM pg_roles WHERE rolname = 'studio_runtime') THEN
                REVOKE ALL PRIVILEGES ON TABLE alembic_version FROM studio_runtime;
            END IF;
        END
        $$
    """)


def downgrade():
    pass

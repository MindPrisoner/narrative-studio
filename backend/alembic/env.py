from alembic import context
from app import model_settings, models, sharing, throttle  # noqa: F401
from app.ai import models as ai_models  # noqa: F401
from app.db import Base, engine


def migrate():
    with context.begin_transaction():
        context.run_migrations()


if context.is_offline_mode():
    context.configure(url=engine.url, target_metadata=Base.metadata, literal_binds=True)
    migrate()
else:
    with engine.connect() as connection:
        context.configure(connection=connection, target_metadata=Base.metadata)
        migrate()

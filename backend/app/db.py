import os
from collections.abc import Iterator
from typing import ClassVar

from sqlalchemy import create_engine
from sqlalchemy.dialects.postgresql import JSONB
from sqlalchemy.orm import DeclarativeBase, Session, sessionmaker


class Base(DeclarativeBase):
    type_annotation_map: ClassVar = {dict: JSONB}


engine = create_engine(
    os.environ["STUDIO_DATABASE_URL"],
    connect_args={"options": "-c timezone=UTC"},
    pool_pre_ping=True,
    pool_size=5,
    max_overflow=5,
    pool_timeout=10,
    hide_parameters=True,
)
SessionLocal = sessionmaker(engine, expire_on_commit=False)


def get_db() -> Iterator[Session]:
    with SessionLocal.begin() as session:
        yield session

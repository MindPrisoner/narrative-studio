"""Shared authentication request limits for PostgreSQL deployments."""

import hashlib
import os
import time

from sqlalchemy import BigInteger, Integer, String, delete
from sqlalchemy.dialects.postgresql import insert
from sqlalchemy.orm import Mapped, mapped_column

from .db import Base, SessionLocal


class AuthWindow(Base):
    __tablename__ = "auth_windows"

    key: Mapped[str] = mapped_column(String(64), primary_key=True)
    minute: Mapped[int] = mapped_column(BigInteger, index=True)
    count: Mapped[int] = mapped_column(Integer)


def allow_auth_request(address: str) -> bool:
    minute = int(time.time() // 60)
    key = hashlib.sha256(f"{address}:{minute}".encode()).hexdigest()
    limit = int(os.getenv("STUDIO_AUTH_REQUESTS_PER_MINUTE", "120"))
    with SessionLocal.begin() as db:
        db.execute(delete(AuthWindow).where(AuthWindow.minute < minute - 2))
        statement = insert(AuthWindow).values(key=key, minute=minute, count=1)
        statement = statement.on_conflict_do_update(
            index_elements=[AuthWindow.key], set_={"count": AuthWindow.count + 1}
        ).returning(AuthWindow.count)
        count = db.scalar(statement)
    return count <= limit

"""Instance-wide model settings. Secrets are encrypted with PostgreSQL pgcrypto."""

import json
import os
import re
from contextlib import contextmanager
from contextvars import ContextVar
from datetime import datetime

from sqlalchemy import CheckConstraint, DateTime, Integer, LargeBinary, text
from sqlalchemy.exc import SQLAlchemyError
from sqlalchemy.orm import Mapped, Session, mapped_column

from .db import Base, SessionLocal
from .models import now

DEFAULTS = {
    "STUDIO_LLM_BASE_URL": "",
    "STUDIO_LLM_MODEL": "",
    "STUDIO_LLM_API_KEY": "",
    "STUDIO_LLM_MAX_TOKENS": "8192",
    "STUDIO_LLM_STREAM_USAGE": "1",
    "STUDIO_EMBEDDING_BASE_URL": "",
    "STUDIO_EMBEDDING_MODEL": "",
    "STUDIO_EMBEDDING_REVISION": "",
    "STUDIO_EMBEDDING_API_KEY": "",
}


class ModelSettings(Base):
    __tablename__ = "model_settings"
    __table_args__ = (CheckConstraint("id = 1"),)
    id: Mapped[int] = mapped_column(Integer, primary_key=True)
    version: Mapped[int] = mapped_column(Integer)
    ciphertext: Mapped[bytes] = mapped_column(LargeBinary)
    updated_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=now, onupdate=now)


class SettingsUnavailable(ValueError):
    pass


def master_key() -> str | None:
    value = os.getenv("STUDIO_SETTINGS_KEY", "").strip()
    return value if re.fullmatch(r"[0-9a-fA-F]{64}", value) else None


def environment() -> dict[str, str]:
    return {name: os.getenv(name, default).strip() for name, default in DEFAULTS.items()}


def read(db: Session) -> tuple[dict[str, str], int]:
    row = db.get(ModelSettings, 1)
    if row is None:
        return environment(), 0
    key = master_key()
    if not key:
        raise SettingsUnavailable("请恢复部署时的 STUDIO_SETTINGS_KEY")
    try:
        value = db.scalar(
            text("SELECT pgp_sym_decrypt(:data, :key)"), {"data": row.ciphertext, "key": key}
        )
        settings = json.loads(value)
        if set(settings) != set(DEFAULTS) or not all(isinstance(v, str) for v in settings.values()):
            raise ValueError("invalid settings")
    except (SQLAlchemyError, ValueError, TypeError):
        raise SettingsUnavailable("模型配置无法解密，请核对部署密钥") from None
    return settings, row.version


def load() -> dict[str, str]:
    with SessionLocal() as db:
        return read(db)[0]


def save(db: Session, values: dict[str, str], expected: int) -> int:
    key = master_key()
    if not key:
        raise SettingsUnavailable("请先设置 STUDIO_SETTINGS_KEY")
    db.execute(text("SELECT pg_advisory_xact_lock(72819344)"))
    # The caller may have read the row before waiting for another writer.
    db.expire_all()
    _, version = read(db)
    if version != expected:
        raise SettingsUnavailable("配置已被其他管理员修改，请重新加载")
    ciphertext = db.scalar(
        text("SELECT pgp_sym_encrypt(:data, :key, 'cipher-algo=aes256,compress-algo=0')"),
        {"data": json.dumps(values, ensure_ascii=False), "key": key},
    )
    row = db.get(ModelSettings, 1)
    if row is None:
        row = ModelSettings(id=1, version=1, ciphertext=ciphertext)
        db.add(row)
    else:
        row.version += 1
        row.ciphertext = ciphertext
    db.flush()
    return row.version


_active: ContextVar[dict[str, str] | None] = ContextVar("studio_model_settings", default=None)


def current() -> dict[str, str]:
    return _active.get() or environment()


@contextmanager
def use(values: dict[str, str]):
    token = _active.set(values)
    try:
        yield
    finally:
        _active.reset(token)

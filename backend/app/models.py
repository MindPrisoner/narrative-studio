from datetime import UTC, datetime

from sqlalchemy import (
    Boolean,
    DateTime,
    ForeignKey,
    ForeignKeyConstraint,
    String,
    UniqueConstraint,
    text,
)
from sqlalchemy.orm import Mapped, mapped_column

from .db import Base


def now() -> datetime:
    return datetime.now(UTC)


class User(Base):
    __tablename__ = "users"
    id: Mapped[int] = mapped_column(primary_key=True)
    username: Mapped[str] = mapped_column(String(64), unique=True)
    password_hash: Mapped[str]
    is_admin: Mapped[bool] = mapped_column(Boolean, default=False, server_default=text("false"))


class LoginSession(Base):
    __tablename__ = "login_sessions"
    digest: Mapped[str] = mapped_column(String(64), primary_key=True)
    user_id: Mapped[int] = mapped_column(ForeignKey("users.id", ondelete="CASCADE"))
    expires_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), index=True)


class Versioned:
    version: Mapped[int] = mapped_column(default=1)
    updated_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=now, onupdate=now)


class Work(Versioned, Base):
    __tablename__ = "works"
    id: Mapped[int] = mapped_column(primary_key=True)
    owner_id: Mapped[int] = mapped_column(ForeignKey("users.id", ondelete="CASCADE"), index=True)
    title: Mapped[str] = mapped_column(String(200))
    outline: Mapped[str]
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=now)


class WorkItem:
    id: Mapped[int] = mapped_column(primary_key=True)
    work_id: Mapped[int] = mapped_column(ForeignKey("works.id", ondelete="CASCADE"), index=True)


class Volume(WorkItem, Versioned, Base):
    __tablename__ = "volumes"
    __table_args__ = (UniqueConstraint("work_id", "id"),)
    title: Mapped[str] = mapped_column(String(200))
    outline: Mapped[str]
    position: Mapped[int]


class Chapter(WorkItem, Versioned, Base):
    __tablename__ = "chapters"
    __table_args__ = (
        UniqueConstraint("work_id", "id"),
        ForeignKeyConstraint(["work_id", "volume_id"], ["volumes.work_id", "volumes.id"]),
    )
    title: Mapped[str] = mapped_column(String(200))
    outline: Mapped[str]
    position: Mapped[int]
    volume_id: Mapped[int | None]
    content: Mapped[dict]
    plain_text: Mapped[str]
    word_count: Mapped[int]


class ChapterVersion(Base):
    __tablename__ = "chapter_versions"
    generated_by_run_id: Mapped[int | None] = mapped_column(
        ForeignKey("ai_runs.id", ondelete="SET NULL")
    )
    save_kind: Mapped[str] = mapped_column(
        String(12), default="manual", server_default=text("'manual'")
    )
    chapter_id: Mapped[int] = mapped_column(
        ForeignKey("chapters.id", ondelete="CASCADE"), primary_key=True
    )
    version: Mapped[int] = mapped_column(primary_key=True)
    title: Mapped[str]
    outline: Mapped[str]
    position: Mapped[int]
    volume_id: Mapped[int | None]
    content: Mapped[dict]
    word_count: Mapped[int]
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=now)


class Comment(Base):
    __tablename__ = "comments"
    __table_args__ = (
        ForeignKeyConstraint(
            ["chapter_id", "version"],
            ["chapter_versions.chapter_id", "chapter_versions.version"],
            ondelete="CASCADE",
        ),
    )
    id: Mapped[int] = mapped_column(primary_key=True)
    chapter_id: Mapped[int] = mapped_column(index=True)
    version: Mapped[int]
    text: Mapped[str]
    quote: Mapped[str]
    resolved: Mapped[bool] = mapped_column(default=False)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=now)


class Entry(WorkItem, Versioned, Base):
    __tablename__ = "entries"
    __table_args__ = (
        UniqueConstraint("work_id", "id"),
        ForeignKeyConstraint(["work_id", "chapter_id"], ["chapters.work_id", "chapters.id"]),
    )
    kind: Mapped[str] = mapped_column(String(32))
    title: Mapped[str] = mapped_column(String(200))
    body: Mapped[str]
    status: Mapped[str] = mapped_column(String(8))
    category: Mapped[str] = mapped_column(String(80))
    data: Mapped[dict]
    chapter_id: Mapped[int | None]


class Relation(WorkItem, Versioned, Base):
    __tablename__ = "relations"
    __table_args__ = (
        ForeignKeyConstraint(["work_id", "source_id"], ["entries.work_id", "entries.id"]),
        ForeignKeyConstraint(["work_id", "target_id"], ["entries.work_id", "entries.id"]),
        ForeignKeyConstraint(["work_id", "chapter_id"], ["chapters.work_id", "chapters.id"]),
    )
    source_id: Mapped[int]
    target_id: Mapped[int]
    label: Mapped[str] = mapped_column(String(100))
    body: Mapped[str]
    status: Mapped[str] = mapped_column(String(8))
    chapter_id: Mapped[int | None]

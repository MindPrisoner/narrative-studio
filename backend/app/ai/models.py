from datetime import datetime

from pgvector.sqlalchemy import Vector
from sqlalchemy import JSON, DateTime, ForeignKey, Text, UniqueConstraint, func
from sqlalchemy.orm import Mapped, mapped_column

from app.db import Base
from app.models import Work


class Run(Base):
    __tablename__ = "ai_runs"

    id: Mapped[int] = mapped_column(primary_key=True)
    work_id: Mapped[int] = mapped_column(ForeignKey(Work.id, ondelete="CASCADE"), index=True)
    chapter_id: Mapped[int | None]
    thread_id: Mapped[int | None] = mapped_column(index=True)
    role: Mapped[str]
    prompt: Mapped[str] = mapped_column(Text)
    external: Mapped[bool]
    status: Mapped[str] = mapped_column(default="queued")
    output: Mapped[str] = mapped_column(Text, default="")
    sources: Mapped[list] = mapped_column(JSON, default=list)
    traces: Mapped[list] = mapped_column(JSON, default=list)
    findings: Mapped[list] = mapped_column(JSON, default=list)
    proposal: Mapped[dict | None] = mapped_column(JSON)
    selection: Mapped[str | None] = mapped_column(Text)
    context_selection: Mapped[dict | None] = mapped_column(JSON)
    execution: Mapped[dict | None] = mapped_column(JSON)
    request_key: Mapped[str | None]
    error: Mapped[str | None]
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), server_default=func.now())
    updated_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), server_default=func.now(), onupdate=func.now()
    )


class Memory(Base):
    __tablename__ = "ai_memories"

    id: Mapped[int] = mapped_column(primary_key=True)
    work_id: Mapped[int] = mapped_column(ForeignKey(Work.id, ondelete="CASCADE"), index=True)
    run_id: Mapped[int] = mapped_column(ForeignKey(Run.id, ondelete="CASCADE"), unique=True)
    text: Mapped[str] = mapped_column(Text)


class Chunk(Base):
    __tablename__ = "ai_chunks"
    __table_args__ = (UniqueConstraint("work_id", "kind", "ref", "paragraph", "part"),)

    id: Mapped[int] = mapped_column(primary_key=True)
    work_id: Mapped[int] = mapped_column(ForeignKey(Work.id, ondelete="CASCADE"), index=True)
    kind: Mapped[str]
    ref: Mapped[int]
    paragraph: Mapped[int]
    part: Mapped[int]
    revision: Mapped[int]
    title: Mapped[str]
    chapter_id: Mapped[int | None]
    excerpt: Mapped[str] = mapped_column(Text)
    vector: Mapped[list] = mapped_column(Vector(384))
    semantic: Mapped[list | None] = mapped_column(Vector())
    embedding_model: Mapped[str | None]
    source_hash: Mapped[str | None]

    def source(self) -> dict:
        return {
            "kind": self.kind,
            "id": self.ref,
            "title": self.title,
            "excerpt": self.excerpt,
            "revision": self.revision,
            "paragraph": self.paragraph,
            "offset": self.part,
            "chapter_id": self.chapter_id,
        }


class SemanticIndex(Base):
    __tablename__ = "semantic_indexes"

    id: Mapped[int] = mapped_column(primary_key=True)
    work_id: Mapped[int] = mapped_column(ForeignKey(Work.id, ondelete="CASCADE"), index=True)
    identity: Mapped[str]
    model: Mapped[str]
    revision: Mapped[str]
    chunking: Mapped[str]
    dimension: Mapped[int | None]
    status: Mapped[str]
    lease: Mapped[str | None]
    lease_until: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    error: Mapped[str | None]
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), server_default=func.now())


class SemanticVector(Base):
    __tablename__ = "semantic_vectors"

    index_id: Mapped[int] = mapped_column(
        ForeignKey(SemanticIndex.id, ondelete="CASCADE"), primary_key=True
    )
    chunk_id: Mapped[int] = mapped_column(
        ForeignKey(Chunk.id, ondelete="CASCADE"), primary_key=True
    )
    source_hash: Mapped[str]
    vector: Mapped[list] = mapped_column(Vector())


class IndexPolicy(Base):
    __tablename__ = "semantic_index_policies"

    work_id: Mapped[int] = mapped_column(ForeignKey(Work.id, ondelete="CASCADE"), primary_key=True)
    identity: Mapped[str]
    enabled: Mapped[bool] = mapped_column(default=False)
    next_attempt: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    last_success: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    error: Mapped[str | None] = mapped_column(Text)

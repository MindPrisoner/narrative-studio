"""Resumable, work-scoped semantic generations. Network calls happen outside locks."""

from datetime import timedelta
from hashlib import sha256
from uuid import uuid4

from sqlalchemy import and_, func, insert, literal, select

from app.db import SessionLocal
from app.models import now

from . import provider, retrieval
from .models import Chunk, SemanticIndex, SemanticVector

CHUNKING = "paragraph-700-query-v1"
BATCH = 16


def identity(settings: dict) -> str:
    return sha256(
        "\0".join(
            [settings["endpoint"], settings["model"], settings["revision"], CHUNKING]
        ).encode()
    ).hexdigest()


def missing_rows(index_id: int, work_id: int):
    return (
        select(Chunk)
        .outerjoin(
            SemanticVector,
            and_(
                SemanticVector.chunk_id == Chunk.id,
                SemanticVector.index_id == index_id,
                SemanticVector.source_hash == Chunk.source_hash,
            ),
        )
        .where(Chunk.work_id == work_id, SemanticVector.chunk_id.is_(None))
        .order_by(Chunk.id)
    )


def describe(db, index):
    total = db.scalar(select(func.count()).select_from(Chunk).where(Chunk.work_id == index.work_id))
    remaining = db.scalar(
        select(func.count()).select_from(missing_rows(index.id, index.work_id).subquery())
    )
    return {
        "id": index.id,
        "model": index.model,
        "revision": index.revision,
        "dimension": index.dimension,
        "chunking": index.chunking,
        "status": index.status,
        "total": total,
        "indexed": total - remaining,
        "error": index.error,
    }


def start(work_id: int):
    settings = provider.embedding_config()
    if not settings:
        raise ValueError("未配置独立 Embedding 服务")
    with SessionLocal.begin() as db:
        retrieval.refresh_index(db, work_id)
        index = db.scalar(
            select(SemanticIndex)
            .where(
                SemanticIndex.work_id == work_id,
                SemanticIndex.identity == identity(settings),
                SemanticIndex.status == "building",
            )
            .order_by(SemanticIndex.id.desc())
        )
        if not index:
            previous = db.scalar(
                select(SemanticIndex)
                .where(
                    SemanticIndex.work_id == work_id,
                    SemanticIndex.identity == identity(settings),
                    SemanticIndex.status.in_(["ready", "stale", "archived"]),
                )
                .order_by(SemanticIndex.id.desc())
            )
            index = SemanticIndex(
                work_id=work_id,
                identity=identity(settings),
                model=settings["model"],
                revision=settings["revision"],
                chunking=CHUNKING,
                status="building",
            )
            db.add(index)
            db.flush()
            if previous:
                index.dimension = previous.dimension
                db.execute(
                    insert(SemanticVector).from_select(
                        ["index_id", "chunk_id", "source_hash", "vector"],
                        select(
                            literal(index.id),
                            SemanticVector.chunk_id,
                            SemanticVector.source_hash,
                            SemanticVector.vector,
                        )
                        .join(Chunk, Chunk.id == SemanticVector.chunk_id)
                        .where(
                            SemanticVector.index_id == previous.id,
                            Chunk.work_id == work_id,
                            SemanticVector.source_hash == Chunk.source_hash,
                        ),
                    )
                )
        return describe(db, index)


def step(work_id: int, index_id: int):
    settings = provider.embedding_config()
    if not settings:
        raise ValueError("未配置独立 Embedding 服务")
    lease = uuid4().hex
    with SessionLocal.begin() as db:
        retrieval.refresh_index(db, work_id)
        index = db.scalar(
            select(SemanticIndex)
            .where(
                SemanticIndex.id == index_id,
                SemanticIndex.work_id == work_id,
            )
            .with_for_update()
        )
        if not index or index.identity != identity(settings) or index.status != "building":
            raise ValueError("索引不存在或配置已变化")
        if index.lease_until and index.lease_until > now():
            raise ValueError("索引批次正在执行")
        rows = db.scalars(missing_rows(index.id, work_id).limit(BATCH)).all()
        if not rows:
            for old in db.scalars(
                select(SemanticIndex).where(
                    SemanticIndex.work_id == work_id,
                    SemanticIndex.status == "ready",
                )
            ):
                old.status = "archived"
            index.status, index.error = "ready", None
            return describe(db, index)
        inputs = [(row.id, row.source_hash, row.title + " " + row.excerpt) for row in rows]
        index.lease, index.lease_until = lease, now() + timedelta(seconds=120)
    try:
        vectors = provider.embed([item[2] for item in inputs])
        with SessionLocal.begin() as db:
            retrieval.refresh_index(db, work_id)
            index = db.scalar(
                select(SemanticIndex)
                .where(
                    SemanticIndex.id == index_id,
                    SemanticIndex.work_id == work_id,
                )
                .with_for_update()
            )
            if not index or index.lease != lease:
                raise ValueError("索引批次已过期")
            dimension = len(vectors[0])
            if index.dimension and index.dimension != dimension:
                raise ValueError("向量维度已变化，请创建新版本索引")
            index.dimension = dimension
            for (chunk_id, fingerprint, _), vector in zip(inputs, vectors, strict=True):
                chunk = db.get(Chunk, chunk_id)
                if not chunk or chunk.work_id != work_id or chunk.source_hash != fingerprint:
                    continue
                existing = db.get(SemanticVector, (index_id, chunk_id))
                if existing:
                    existing.source_hash, existing.vector = fingerprint, vector
                else:
                    db.add(
                        SemanticVector(
                            index_id=index_id,
                            chunk_id=chunk_id,
                            source_hash=fingerprint,
                            vector=vector,
                        )
                    )
            index.lease, index.lease_until, index.error = None, None, None
            db.flush()
            return describe(db, index)
    except Exception:  # noqa: BLE001 - release the lease for all provider failures
        with SessionLocal.begin() as db:
            index = db.scalar(
                select(SemanticIndex).where(SemanticIndex.id == index_id).with_for_update()
            )
            if index and index.lease == lease:
                index.lease, index.lease_until = None, None
                index.error = "向量请求失败或维度不匹配，请检查服务后重试"
        raise ValueError("向量请求失败或维度不匹配，请检查服务后重试") from None


def rollback(work_id: int, index_id: int):
    with SessionLocal.begin() as db:
        retrieval.refresh_index(db, work_id)
        index = db.scalar(
            select(SemanticIndex)
            .where(
                SemanticIndex.id == index_id,
                SemanticIndex.work_id == work_id,
            )
            .with_for_update()
        )
        if not index or index.status not in {"archived", "ready"}:
            raise ValueError("索引不可恢复")
        if db.scalar(select(missing_rows(index.id, work_id).subquery().c.id).limit(1)):
            raise ValueError("索引与当前作品版本不一致")
        for current in db.scalars(
            select(SemanticIndex).where(
                SemanticIndex.work_id == work_id,
                SemanticIndex.status == "ready",
            )
        ):
            current.status = "archived"
        index.status = "ready"
        return describe(db, index)


def query_vector(work_id: int, query: str):
    settings = provider.embedding_config()
    if not settings:
        return None
    with SessionLocal.begin() as db:
        retrieval.refresh_index(db, work_id)
        index = db.scalar(
            select(SemanticIndex)
            .where(
                SemanticIndex.work_id == work_id,
                SemanticIndex.identity == identity(settings),
                SemanticIndex.status.in_(["ready", "stale"]),
            )
            .order_by((SemanticIndex.status == "ready").desc(), SemanticIndex.id.desc())
        )
        if not index or not index.dimension:
            return None
        index_id, dimension = index.id, index.dimension
    query_input = (
        "Instruct: Given a narrative search query, retrieve relevant passages from the story.\nQuery: "
        + query
        if settings["model"].startswith("Qwen/")
        else query
    )
    vector = provider.embed([query_input])[0]
    if len(vector) != dimension:
        raise ValueError("查询向量维度与索引不一致")
    return index_id, vector


def scores(db, work_id: int, semantic):
    index_id, vector = semantic
    return dict(
        db.execute(
            select(Chunk.id, SemanticVector.vector.cosine_distance(vector))
            .join(SemanticVector, SemanticVector.chunk_id == Chunk.id)
            .join(SemanticIndex, SemanticIndex.id == SemanticVector.index_id)
            .where(
                Chunk.work_id == work_id,
                SemanticIndex.work_id == work_id,
                SemanticIndex.id == index_id,
                SemanticIndex.status.in_(["ready", "stale"]),
                SemanticVector.source_hash == Chunk.source_hash,
            )
        ).all()
    )

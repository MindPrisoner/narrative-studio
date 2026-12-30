import os
from datetime import timedelta
from types import SimpleNamespace
from typing import Annotated, Literal

from fastapi import APIRouter, Depends, HTTPException, Query, Request
from fastapi.responses import StreamingResponse
from pydantic import BaseModel, ConfigDict, Field
from sqlalchemy import func, select, text, update
from sqlalchemy.orm import Session

from app import model_settings
from app.auth import current_user
from app.db import get_db
from app.documents import plain_text, validate_doc
from app.models import Chapter, User, now
from app.works import ItemId, check_version, get_item, owned_work, snapshot
from app.world import EntryInput, create_entry

from . import jobs, patches, provider, retrieval, runner, semantic
from .models import IndexPolicy, Memory, Run, SemanticIndex

router = APIRouter(prefix="/works/{work_id}/ai", tags=["创作助手"])
DB = Annotated[Session, Depends(get_db, scope="function")]
Author = Annotated[User, Depends(current_user, scope="function")]


class ContextSelection(BaseModel):
    model_config = ConfigDict(extra="forbid")
    sources: list[str] = Field(max_length=300)
    history: list[ItemId] = Field(default_factory=list, max_length=3)
    outline: bool = True
    work_digest: str = Field(pattern=r"^[a-f0-9]{64}$")


class Task(BaseModel):
    model_config = ConfigDict(extra="forbid", str_strip_whitespace=True)
    role: Literal[
        "writer",
        "review",
        "world",
        "character",
        "plot",
        "memory",
        "storyboard",
        "screenplay",
        "consistency",
        "coordinator",
    ]
    prompt: str = Field(min_length=1, max_length=6000, pattern=r"^[^\x00]+$")
    chapter_id: ItemId | None = None
    thread_id: ItemId | None = None
    external: bool = Field(default=False, strict=True)
    selection: str | None = Field(
        default=None, min_length=1, max_length=6000, pattern=r"^[^\x00]+$"
    )
    request_key: str | None = Field(
        default=None, min_length=8, max_length=80, pattern=r"^[a-zA-Z0-9_-]+$"
    )
    context_selection: ContextSelection | None = None


class Approval(BaseModel):
    model_config = ConfigDict(extra="forbid")
    title: str | None = Field(default=None, min_length=1, max_length=200, pattern=r"^[^\x00]+$")
    body: str | None = Field(default=None, min_length=1, max_length=50000, pattern=r"^[^\x00]+$")
    version: ItemId | None = None


class Resume(BaseModel):
    model_config = ConfigDict(extra="forbid")
    external: bool = Field(default=False, strict=True)


class IndexConsent(BaseModel):
    model_config = ConfigDict(extra="forbid")
    destination: str


class AutoIndexConsent(IndexConsent):
    enabled: bool = Field(strict=True)


class SemanticSearch(IndexConsent):
    query: str = Field(min_length=1, max_length=500, pattern=r"^[^\x00]+$")


def check_embedding_consent(consent: IndexConsent):
    settings = provider.embedding_config()
    if not settings or consent.destination != semantic.identity(settings):
        raise HTTPException(409, "请确认当前向量服务及数据传输目的地")


def get_run(db: Session, user: User, work_id: ItemId, run_id: ItemId, lock: bool = False) -> Run:
    owned_work(db, user, work_id)
    stmt = select(Run).where(Run.id == run_id, Run.work_id == work_id)
    run = db.scalar(stmt.with_for_update() if lock else stmt)
    if not run:
        raise HTTPException(404, "任务不存在")
    return run


@router.get("/config")
def settings(work_id: ItemId, user: Author, db: DB):
    owned_work(db, user, work_id)
    config = provider.config()
    config["index_identity"] = (
        semantic.identity(config["embedding_config"]) if config["embedding"] else None
    )
    return config


@router.get("/indexes")
def indexes(work_id: ItemId, user: Author, db: DB):
    owned_work(db, user, work_id)
    retrieval.refresh_index(db, work_id)
    rows = db.scalars(
        select(SemanticIndex)
        .where(SemanticIndex.work_id == work_id)
        .order_by(SemanticIndex.id.desc())
    )
    return [semantic.describe(db, row) for row in rows]


@router.get("/indexes/auto")
def auto_index_status(work_id: ItemId, user: Author, db: DB):
    owned_work(db, user, work_id)
    policy = db.get(IndexPolicy, work_id)
    settings = provider.embedding_config()
    current_identity = semantic.identity(settings) if settings else None
    return {
        "enabled": bool(policy and policy.enabled and policy.identity == current_identity),
        "configuration_changed": bool(
            policy and policy.enabled and policy.identity != current_identity
        ),
        "worker_enabled": os.getenv("STUDIO_INDEX_WORKER", "1") == "1",
        "last_success": policy.last_success if policy else None,
        "error": policy.error if policy else None,
    }


@router.post("/indexes/auto")
def auto_index(work_id: ItemId, consent: AutoIndexConsent, user: Author, db: DB):
    owned_work(db, user, work_id, lock=True)
    if consent.enabled:
        check_embedding_consent(consent)
    policy = db.get(IndexPolicy, work_id)
    if not policy:
        if not consent.enabled:
            return {"enabled": False}
        policy = IndexPolicy(work_id=work_id, identity=consent.destination)
        db.add(policy)
    if consent.enabled:
        policy.identity = consent.destination
    policy.enabled = consent.enabled
    policy.next_attempt, policy.error = None, None
    db.flush()
    return {"enabled": policy.enabled}


@router.post("/indexes")
def start_index(work_id: ItemId, consent: IndexConsent, user: Author, db: DB):
    owned_work(db, user, work_id)
    check_embedding_consent(consent)
    try:
        return semantic.start(work_id)
    except ValueError as exc:
        raise HTTPException(409, str(exc)) from exc


@router.post("/indexes/{index_id}/step")
def step_index(work_id: ItemId, index_id: ItemId, consent: IndexConsent, user: Author, db: DB):
    owned_work(db, user, work_id)
    check_embedding_consent(consent)
    try:
        return semantic.step(work_id, index_id)
    except ValueError as exc:
        raise HTTPException(409, str(exc)) from exc


@router.post("/indexes/{index_id}/rollback")
def rollback_index(work_id: ItemId, index_id: ItemId, user: Author, db: DB):
    owned_work(db, user, work_id)
    try:
        return semantic.rollback(work_id, index_id)
    except ValueError as exc:
        raise HTTPException(409, str(exc)) from exc


@router.get("/search")
def search(
    work_id: ItemId,
    user: Author,
    db: DB,
    q: str = Query(min_length=1, max_length=500, pattern=r"^[^\x00]+$"),
):
    owned_work(db, user, work_id)
    return retrieval.search(db, work_id, q.strip())


@router.post("/search")
def semantic_search(work_id: ItemId, request: SemanticSearch, user: Author, db: DB):
    owned_work(db, user, work_id)
    check_embedding_consent(request)
    # No database lock is held across the model request.
    try:
        vector = semantic.query_vector(work_id, request.query)
    except Exception:  # noqa: BLE001 - preserve local search when the provider fails
        vector = None
    return {
        "mode": "hybrid" if vector else "local",
        "results": retrieval.search(db, work_id, request.query, semantic=vector),
        "reason": None if vector else "向量服务不可用或索引尚未完成，已使用本地检索",
    }


@router.get("/runs")
def list_runs(work_id: ItemId, user: Author, db: DB):
    owned_work(db, user, work_id)
    runs = db.scalars(select(Run).where(Run.work_id == work_id).order_by(Run.id.desc()).limit(100))
    return [runner.snapshot(run) for run in runs]


@router.post("/context")
def preview_context(work_id: ItemId, task: Task, user: Author, db: DB):
    work = owned_work(db, user, work_id)
    chapter = None
    if task.chapter_id:
        chapter = db.scalar(
            select(Chapter).where(Chapter.id == task.chapter_id, Chapter.work_id == work_id)
        )
        if chapter is None:
            raise HTTPException(404, "章节不存在")
    candidate = SimpleNamespace(
        work_id=work_id, role=task.role, prompt=task.prompt, selection=task.selection
    )
    try:
        sources = runner.collect_sources(db, candidate, chapter)
    except ValueError as exc:
        raise HTTPException(422, str(exc)) from exc
    history = []
    if task.thread_id:
        if not db.scalar(
            select(Run.id).where(
                Run.id == task.thread_id, Run.work_id == work_id, Run.thread_id == task.thread_id
            )
        ):
            raise HTTPException(404, "会话不存在")
        history = db.scalars(
            select(Run)
            .where(
                Run.work_id == work_id,
                Run.thread_id == task.thread_id,
                Run.status.in_(["completed", "approved"]),
            )
            .order_by(Run.id.desc())
            .limit(3)
        ).all()
    return {
        "sources": [{"key": runner.source_identity(s), "source": s} for s in sources],
        "history": [{"id": r.id, "prompt": r.prompt, "output": r.output[:2500]} for r in history],
        "title": work.title,
        "outline": work.outline[:1500],
        "work_digest": runner.work_identity(work),
    }


@router.post("/runs", status_code=201)
def create_run(work_id: ItemId, task: Task, user: Author, db: DB):
    owned_work(db, user, work_id, lock=True)
    if task.request_key:
        existing = db.scalar(
            select(Run).where(Run.work_id == work_id, Run.request_key == task.request_key)
        )
        if existing:
            values = task.model_dump()
            if values["thread_id"] is None and existing.thread_id == existing.id:
                values.pop("thread_id")
            if any(getattr(existing, key) != value for key, value in values.items()):
                raise HTTPException(409, "请求标识已用于其他任务")
            return runner.snapshot(existing)
    config = provider.config()
    if task.external and not config["model"]:
        raise HTTPException(409, "未配置模型")
    if not task.external and task.role not in runner.LOCAL_ROLES:
        raise HTTPException(409, "此任务需要配置模型并确认数据传输")
    if task.chapter_id is not None and not db.scalar(
        select(Chapter.id).where(Chapter.id == task.chapter_id, Chapter.work_id == work_id)
    ):
        raise HTTPException(404, "章节不存在")
    if task.role == "storyboard" and task.chapter_id is None:
        raise HTTPException(422, "请选择章节")
    if task.role == "screenplay" and task.chapter_id is None:
        raise HTTPException(422, "请选择改编章节")
    if task.selection:
        chapter = db.scalar(
            select(Chapter).where(Chapter.id == task.chapter_id, Chapter.work_id == work_id)
        )
        if (
            task.role != "review"
            or not chapter
            or plain_text(chapter.content).count(task.selection) != 1
        ):
            raise HTTPException(422, "审稿选区必须在所选章节中唯一出现")
    if task.thread_id is not None and not db.scalar(
        select(Run.id).where(
            Run.id == task.thread_id, Run.work_id == work_id, Run.thread_id == task.thread_id
        )
    ):
        raise HTTPException(404, "会话不存在")
    run = Run(work_id=work_id, **task.model_dump())
    if task.external:
        run.traces = [{"tool": "consent", "detail": provider.destination(config)}]
    db.add(run)
    db.flush()
    if run.thread_id is None:
        run.thread_id = run.id
    return runner.snapshot(run)


@router.post("/runs/{run_id}/stream")
def stream(work_id: ItemId, run_id: ItemId, user: Author, db: DB, request: Request):
    if request.headers.get("sec-fetch-site") == "cross-site":
        raise HTTPException(403, "禁止跨站启动任务")
    run = get_run(db, user, work_id, run_id, lock=True)
    start = False
    if runner.snapshot(run)["recoverable"]:
        raise HTTPException(409, "任务已过期，请重新排队")
    if run.status == "queued":
        if run.external and (
            not run.traces or run.traces[0]["detail"] != provider.destination(provider.config())
        ):
            raise HTTPException(409, "模型配置已变化，请重新提交并确认数据传输")
        db.execute(text("SELECT pg_advisory_xact_lock(72819341)"))
        db.execute(
            update(Run)
            .where(Run.status == "running", Run.updated_at < now() - timedelta(minutes=5))
            .values(status="failed", error="任务执行超时，请重试")
        )
        active = db.scalar(select(func.count()).select_from(Run).where(Run.status == "running"))
        if active >= jobs.LIMIT:
            raise HTTPException(429, "任务并发已满，请稍后重试")
        run.status = "running"
        run.updated_at = now()
        db.flush()
        start = True
    if run.status == "running":
        content = jobs.events(
            run.id,
            runner.snapshot(run),
            start=start,
            started_at=run.updated_at,
            settings=model_settings.current(),
        )
    else:
        content = iter([runner.event("done", runner.snapshot(run))])
    return StreamingResponse(
        content,
        media_type="text/event-stream",
        headers={"X-Accel-Buffering": "no", "Cache-Control": "no-store"},
    )


@router.get("/runs/{run_id}")
def run_status(work_id: ItemId, run_id: ItemId, user: Author, db: DB):
    return runner.snapshot(get_run(db, user, work_id, run_id))


@router.post("/runs/{run_id}/cancel")
def cancel(work_id: ItemId, run_id: ItemId, user: Author, db: DB):
    run = get_run(db, user, work_id, run_id, lock=True)
    if run.status not in {"queued", "running"}:
        raise HTTPException(409, "任务已结束")
    run.status = "cancelled"
    return runner.snapshot(run)


@router.post("/runs/{run_id}/resume")
def resume(work_id: ItemId, run_id: ItemId, user: Author, db: DB, consent: Resume | None = None):
    run = get_run(db, user, work_id, run_id, lock=True)
    stale = run.status == "running" and run.updated_at < now() - timedelta(minutes=5)
    if run.status not in {"cancelled", "failed"} and not stale:
        raise HTTPException(409, "当前任务无法恢复")
    if run.external and (not consent or not consent.external):
        raise HTTPException(409, "恢复外部任务前请确认数据传输")
    if run.external and (
        not run.traces or run.traces[0]["detail"] != provider.destination(provider.config())
    ):
        raise HTTPException(409, "模型配置已变化，请重新提交并确认数据传输")
    run.status, run.error, run.output = "queued", None, ""
    run.proposal = None
    run.sources, run.findings = [], []
    run.traces = [trace for trace in run.traces if trace["tool"] == "consent"]
    return runner.snapshot(run)


@router.post("/runs/{run_id}/approve")
def approve(work_id: ItemId, run_id: ItemId, user: Author, db: DB, edits: Approval | None = None):
    owned_work(db, user, work_id, lock=True)
    run = get_run(db, user, work_id, run_id, lock=True)
    if run.status != "pending" or not run.proposal:
        raise HTTPException(409, "没有待确认的提案")
    if "version" in run.proposal:
        chapter = get_item(db, Chapter, work_id, run.chapter_id)
        check_version(chapter, run.proposal["version"])
        if edits and edits.version is not None:
            check_version(chapter, edits.version)
    proposal = {
        **run.proposal,
        **(edits.model_dump(exclude={"version"}, exclude_none=True) if edits else {}),
    }
    if proposal["kind"] == "memory":
        normalized = " ".join(proposal["body"].split()).casefold()
        if any(
            " ".join(text.split()).casefold() == normalized
            for text in db.scalars(select(Memory.text).where(Memory.work_id == work_id))
        ):
            raise HTTPException(409, "已有相同记忆，请检查现有记录")
        db.add(Memory(work_id=work_id, run_id=run.id, text=proposal["body"]))
    elif proposal["kind"] == "chapter":
        if not edits or not edits.body or edits.version is None:
            raise HTTPException(422, "请确认正文和章节版本")
        try:
            if proposal["action"] == "patch":
                chapter.content = patches.apply_text_edit(
                    chapter.content, proposal["before"], edits.body, selection=proposal["selection"]
                )
            elif proposal["action"] == "append":
                blocks = list(chapter.content["content"])
                for line in edits.body.splitlines():
                    block = {"type": "paragraph"}
                    if line:
                        block["content"] = [{"type": "text", "text": line}]
                    blocks.append(block)
                chapter.content = validate_doc({"type": "doc", "content": blocks})
            else:
                raise ValueError("旧整章替换提案请重新生成")
        except ValueError as exc:
            raise HTTPException(422, str(exc)) from exc
        chapter.version += 1
        snapshot(db, chapter, run.id)
    else:
        entry = EntryInput(
            kind=proposal["kind"],
            title=proposal["title"],
            body=proposal["body"],
            status="canon",
            chapter_id=run.chapter_id,
            data={**proposal.get("data", {}), "generated_by_run_id": run.id},
        )
        create_entry(db, work_id, entry)
    run.proposal = proposal
    run.status = "approved"
    return runner.snapshot(run)


@router.post("/runs/{run_id}/reject")
def reject(work_id: ItemId, run_id: ItemId, user: Author, db: DB):
    run = get_run(db, user, work_id, run_id, lock=True)
    if run.status != "pending":
        raise HTTPException(409, "没有待确认的提案")
    run.status = "rejected"
    return runner.snapshot(run)


@router.get("/memories")
def memories(work_id: ItemId, user: Author, db: DB):
    owned_work(db, user, work_id)
    rows = db.scalars(select(Memory).where(Memory.work_id == work_id).order_by(Memory.id.desc()))
    return [{"id": row.id, "text": row.text, "run_id": row.run_id} for row in rows]


@router.delete("/memories/{memory_id}", status_code=204)
def forget(work_id: ItemId, memory_id: ItemId, user: Author, db: DB):
    owned_work(db, user, work_id)
    memory = db.scalar(select(Memory).where(Memory.work_id == work_id, Memory.id == memory_id))
    if not memory:
        raise HTTPException(404, "记忆不存在")
    db.delete(memory)

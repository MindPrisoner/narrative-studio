from datetime import UTC, datetime, timedelta
from typing import Annotated, Literal
from urllib.parse import quote

from fastapi import APIRouter, Depends, Form, HTTPException, Response, UploadFile
from pydantic import BaseModel, ConfigDict, Field, StringConstraints
from sqlalchemy import func, or_, select
from sqlalchemy.orm import Session

from .auth import current_user
from .db import get_db
from .documents import (
    RichText,
    count_words,
    empty_document,
    export_docx,
    import_file,
    markdown,
    plain_text,
)
from .models import Chapter, ChapterVersion, Comment, Entry, Relation, User, Volume, Work

router = APIRouter(prefix="/works", tags=["作品"])
DB = Annotated[Session, Depends(get_db, scope="function")]
Author = Annotated[User, Depends(current_user)]
Title = Annotated[
    str,
    StringConstraints(strip_whitespace=True, min_length=1, max_length=200, pattern=r"^[^\x00]+$"),
]
Position = Annotated[int, Field(ge=0, le=1_000_000_000)]
ItemId = Annotated[int, Field(ge=1, le=2**31 - 1)]


class Revision(BaseModel):
    version: ItemId


class WorkInput(BaseModel):
    title: Title
    outline: str = Field(default="", max_length=200_000, pattern=r"^[^\x00]*$")


class WorkUpdate(WorkInput, Revision):
    pass


class WorkView(WorkUpdate):
    model_config = ConfigDict(from_attributes=True)
    id: int
    created_at: datetime
    updated_at: datetime
    is_owner: bool = True

    @classmethod
    def for_user(cls, work: Work, user: User):
        result = cls.model_validate(work)
        result.is_owner = work.owner_id == user.id
        return result


class VolumeInput(WorkInput):
    position: Position | None = None


class VolumeUpdate(WorkUpdate):
    position: Position


class VolumeView(VolumeUpdate):
    id: int


class ChapterInput(VolumeInput):
    volume_id: ItemId | None = None
    content: RichText = Field(default_factory=empty_document)


class ChapterUpdate(VolumeUpdate):
    volume_id: ItemId | None
    content: RichText
    save_kind: Literal["auto", "manual"] = "manual"


class ChapterOrder(BaseModel):
    order: list[ItemId] = Field(max_length=10000)
    versions: dict[int, ItemId]


class ChapterSummary(Revision):
    id: int
    title: str
    volume_id: int | None
    position: int
    word_count: int
    updated_at: datetime


class ChapterView(ChapterSummary):
    outline: str
    content: dict


class VersionSummary(Revision):
    title: str
    word_count: int
    created_at: datetime
    generated_by_run_id: int | None = None
    save_kind: Literal["auto", "manual"] = "manual"


class CommentInput(Revision):
    text: Annotated[
        str,
        StringConstraints(
            strip_whitespace=True, min_length=1, max_length=20_000, pattern=r"^[^\x00]+$"
        ),
    ]
    quote: str = Field(default="", max_length=20_000, pattern=r"^[^\x00]*$")


class CommentUpdate(BaseModel):
    resolved: bool


class CommentView(CommentInput, CommentUpdate):
    id: int
    created_at: datetime


def owned_work(db: Session, user: User, work_id: int, *, lock=False, read_only=False) -> Work:
    if not 1 <= work_id <= 2**31 - 1:
        raise HTTPException(404, "找不到作品")
    statement = select(Work).where(Work.id == work_id, Work.owner_id == user.id)
    work = db.scalar(statement.with_for_update() if lock else statement)
    if work is None and read_only and not lock:
        from .sharing import reader_work

        work = reader_work(db, user, work_id)
    if work is None:
        raise HTTPException(404, "找不到作品")
    return work


def read_work(db: DB, user: Author, work_id: int) -> Work:
    return owned_work(db, user, work_id, read_only=True)


def write_work(db: DB, user: Author, work_id: int) -> Work:
    # Serialize writes to this work, including reference checks and revision snapshots.
    return owned_work(db, user, work_id, lock=True)


Read = Annotated[Work, Depends(read_work)]
Write = Annotated[Work, Depends(write_work)]


def get_item(db, model, work_id, item_id):
    if not 1 <= item_id <= 2**31 - 1:
        raise HTTPException(404, "找不到记录")
    item = db.scalar(select(model).where(model.work_id == work_id, model.id == item_id))
    if item is None:
        raise HTTPException(404, "找不到记录")
    return item


def check_version(item, version):
    if version != item.version:
        raise HTTPException(409, "版本已更新，请先核对最新内容")


def update(db, item, payload, *, exclude=()):
    check_version(item, payload.version)
    for key, value in payload.model_dump(exclude={"version", *exclude}).items():
        setattr(item, key, value)
    item.version += 1
    db.flush()
    return item


def next_position(db, model, work_id):
    return (
        db.scalar(
            select(func.coalesce(func.max(model.position), 0)).where(model.work_id == work_id)
        )
        + 1
    )


@router.get("", response_model=list[WorkView])
def works(db: DB, user: Author):
    from .sharing import readable_works

    items = db.scalars(select(Work).where(readable_works(user.id)).order_by(Work.updated_at.desc()))
    return [WorkView.for_user(item, user) for item in items]


@router.post("", response_model=WorkView)
def add_work(db: DB, user: Author, payload: WorkInput):
    work = Work(owner_id=user.id, **payload.model_dump())
    db.add(work)
    db.flush()
    return work


@router.get("/{work_id}", response_model=WorkView)
def work_details(work: Read, user: Author):
    return WorkView.for_user(work, user)


@router.put("/{work_id}", response_model=WorkView)
def edit_work(db: DB, work: Write, payload: WorkUpdate):
    return update(db, work, payload)


@router.delete("/{work_id}", status_code=204)
def delete_work(db: DB, work: Write):
    db.delete(work)


@router.get("/{work_id}/volumes", response_model=list[VolumeView])
def volumes(db: DB, work: Read):
    return db.scalars(
        select(Volume).where(Volume.work_id == work.id).order_by(Volume.position, Volume.id)
    ).all()


@router.post("/{work_id}/volumes", response_model=VolumeView)
def add_volume(db: DB, work: Write, payload: VolumeInput):
    if payload.position is None:
        payload.position = next_position(db, Volume, work.id)
    volume = Volume(work_id=work.id, **payload.model_dump())
    db.add(volume)
    db.flush()
    return volume


@router.put("/{work_id}/volumes/{volume_id}", response_model=VolumeView)
def edit_volume(db: DB, work: Write, volume_id: int, payload: VolumeUpdate):
    return update(db, get_item(db, Volume, work.id, volume_id), payload)


@router.delete("/{work_id}/volumes/{volume_id}", status_code=204)
def delete_volume(db: DB, work: Write, volume_id: int):
    volume = get_item(db, Volume, work.id, volume_id)
    if db.scalar(select(Chapter.id).where(Chapter.volume_id == volume_id).limit(1)):
        raise HTTPException(409, "请先移出卷内章节")
    db.delete(volume)


@router.get("/{work_id}/chapters", response_model=list[ChapterSummary])
def chapters(db: DB, work: Read, q: str = ""):
    if "\x00" in q or len(q) > 1024:
        raise HTTPException(422, "搜索词无效")
    statement = select(Chapter).where(Chapter.work_id == work.id)
    if q:
        statement = statement.where(
            or_(
                Chapter.title.icontains(q, autoescape=True),
                Chapter.outline.icontains(q, autoescape=True),
                Chapter.plain_text.icontains(q, autoescape=True),
            )
        )
    return db.scalars(statement.order_by(Chapter.position, Chapter.id)).all()


@router.post("/{work_id}/chapters/reorder")
def reorder_chapters(db: DB, work: Write, payload: ChapterOrder):
    items = list(db.scalars(select(Chapter).where(Chapter.work_id == work.id)))
    by_id = {item.id: item for item in items}
    if len(payload.order) != len(by_id) or set(payload.order) != set(by_id):
        raise HTTPException(409, "章节目录已变化，请重新载入")
    if set(payload.versions) != set(by_id) or any(
        payload.versions[item.id] != item.version for item in items
    ):
        raise HTTPException(409, "章节版本已变化，请重新载入")
    for position, chapter_id in enumerate(payload.order, 1):
        chapter = by_id[chapter_id]
        if chapter.position != position:
            chapter.position = position
            chapter.version += 1
            snapshot(db, chapter)
    return {"ok": True}


def snapshot(db, chapter, generated_by_run_id=None, *, save_kind="manual"):
    chapter.plain_text = plain_text(chapter.content)
    chapter.word_count = count_words(chapter.plain_text)
    db.flush()
    db.add(
        ChapterVersion(
            generated_by_run_id=generated_by_run_id,
            save_kind=save_kind,
            chapter_id=chapter.id,
            version=chapter.version,
            title=chapter.title,
            outline=chapter.outline,
            position=chapter.position,
            volume_id=chapter.volume_id,
            content=chapter.content,
            word_count=chapter.word_count,
            created_at=chapter.updated_at,
        )
    )
    return chapter


def create_chapter(db, work, payload):
    if payload.volume_id is not None:
        get_item(db, Volume, work.id, payload.volume_id)
    if payload.position is None:
        payload.position = next_position(db, Chapter, work.id)
    chapter = Chapter(work_id=work.id, **payload.model_dump())
    db.add(chapter)
    return snapshot(db, chapter)


@router.post("/{work_id}/chapters", response_model=ChapterView)
def add_chapter(db: DB, work: Write, payload: ChapterInput):
    return create_chapter(db, work, payload)


@router.get("/{work_id}/chapters/{chapter_id}", response_model=ChapterView)
def chapter_details(db: DB, work: Read, chapter_id: int):
    return get_item(db, Chapter, work.id, chapter_id)


@router.put("/{work_id}/chapters/{chapter_id}", response_model=ChapterView)
def edit_chapter(db: DB, work: Write, chapter_id: int, payload: ChapterUpdate):
    chapter = get_item(db, Chapter, work.id, chapter_id)
    if payload.volume_id is not None:
        get_item(db, Volume, work.id, payload.volume_id)
    update(db, chapter, payload, exclude={"save_kind"})
    return snapshot(db, chapter, save_kind=payload.save_kind)


@router.delete("/{work_id}/chapters/{chapter_id}", status_code=204)
def delete_chapter(db: DB, work: Write, chapter_id: int):
    chapter = get_item(db, Chapter, work.id, chapter_id)
    if db.scalar(
        select(Entry.id)
        .where(Entry.work_id == work.id, Entry.data.contains({"resolved_chapter_id": chapter_id}))
        .limit(1)
    ):
        raise HTTPException(409, "请先解除伏笔回收章节关联")
    for model in (Entry, Relation):
        if db.scalar(select(model.id).where(model.chapter_id == chapter_id).limit(1)):
            raise HTTPException(409, "请先解除章节关联")
    db.delete(chapter)


@router.get("/{work_id}/chapters/{chapter_id}/versions", response_model=list[VersionSummary])
def versions(db: DB, work: Read, chapter_id: int):
    get_item(db, Chapter, work.id, chapter_id)
    return db.scalars(
        select(ChapterVersion)
        .where(ChapterVersion.chapter_id == chapter_id)
        .order_by(ChapterVersion.version.desc())
    ).all()


@router.post("/{work_id}/chapters/{chapter_id}/checkpoint", response_model=VersionSummary)
def checkpoint(db: DB, work: Write, chapter_id: int, payload: Revision):
    chapter = get_item(db, Chapter, work.id, chapter_id)
    check_version(chapter, payload.version)
    version = db.get(ChapterVersion, (chapter_id, chapter.version))
    if version is None:
        raise HTTPException(409, "当前版本不存在")
    version.save_kind = "manual"
    return version


def get_version(db, work, chapter_id, version):
    chapter = get_item(db, Chapter, work.id, chapter_id)
    if not 1 <= version <= 2**31 - 1:
        raise HTTPException(404, "找不到历史版本")
    previous = db.get(ChapterVersion, (chapter_id, version))
    if previous is None:
        raise HTTPException(404, "找不到历史版本")
    return chapter, previous


@router.get("/{work_id}/chapters/{chapter_id}/versions/{version}", response_model=ChapterView)
def version_details(db: DB, work: Read, chapter_id: int, version: int):
    _, previous = get_version(db, work, chapter_id, version)
    return ChapterView(
        id=chapter_id,
        title=previous.title,
        outline=previous.outline,
        volume_id=previous.volume_id,
        position=previous.position,
        word_count=previous.word_count,
        content=previous.content,
        version=version,
        updated_at=previous.created_at,
    )


@router.post(
    "/{work_id}/chapters/{chapter_id}/versions/{version}/restore", response_model=ChapterView
)
def restore(db: DB, work: Write, chapter_id: int, version: int, payload: Revision):
    chapter, previous = get_version(db, work, chapter_id, version)
    check_version(chapter, payload.version)
    chapter.title = previous.title
    chapter.outline = previous.outline
    chapter.content = previous.content
    chapter.position = previous.position
    chapter.volume_id = previous.volume_id
    if (
        chapter.volume_id is not None
        and db.scalar(
            select(Volume.id).where(Volume.work_id == work.id, Volume.id == chapter.volume_id)
        )
        is None
    ):
        chapter.volume_id = None
    chapter.version += 1
    return snapshot(db, chapter, previous.generated_by_run_id)


@router.get("/{work_id}/chapters/{chapter_id}/comments", response_model=list[CommentView])
def comments(db: DB, work: Read, chapter_id: int):
    get_item(db, Chapter, work.id, chapter_id)
    return db.scalars(
        select(Comment).where(Comment.chapter_id == chapter_id).order_by(Comment.id)
    ).all()


@router.post("/{work_id}/chapters/{chapter_id}/comments", response_model=CommentView)
def add_comment(db: DB, work: Write, chapter_id: int, payload: CommentInput):
    chapter = get_item(db, Chapter, work.id, chapter_id)
    check_version(chapter, payload.version)
    if payload.quote and payload.quote not in chapter.plain_text:
        raise HTTPException(422, "批注引用与当前正文不符")
    comment = Comment(chapter_id=chapter_id, **payload.model_dump())
    db.add(comment)
    db.flush()
    return comment


def get_comment(db, work, chapter_id, comment_id):
    get_item(db, Chapter, work.id, chapter_id)
    if not 1 <= comment_id <= 2**31 - 1:
        raise HTTPException(404, "找不到批注")
    comment = db.scalar(
        select(Comment).where(Comment.chapter_id == chapter_id, Comment.id == comment_id)
    )
    if comment is None:
        raise HTTPException(404, "找不到批注")
    return comment


@router.put("/{work_id}/chapters/{chapter_id}/comments/{comment_id}", response_model=CommentView)
def edit_comment(db: DB, work: Write, chapter_id: int, comment_id: int, payload: CommentUpdate):
    comment = get_comment(db, work, chapter_id, comment_id)
    comment.resolved = payload.resolved
    return comment


@router.delete("/{work_id}/chapters/{chapter_id}/comments/{comment_id}", status_code=204)
def delete_comment(db: DB, work: Write, chapter_id: int, comment_id: int):
    db.delete(get_comment(db, work, chapter_id, comment_id))


@router.get("/{work_id}/stats")
def stats(db: DB, work: Read):
    count, words = db.execute(
        select(func.count(Chapter.id), func.coalesce(func.sum(Chapter.word_count), 0)).where(
            Chapter.work_id == work.id
        )
    ).one()
    volumes = db.scalar(select(func.count(Volume.id)).where(Volume.work_id == work.id))
    return {"chapter_count": count, "word_count": words, "volume_count": volumes}


@router.get("/{work_id}/stats/activity")
def writing_activity(db: DB, work: Read):
    today = datetime.now(UTC).date()
    start = today - timedelta(days=29)
    previous = func.lag(ChapterVersion.word_count, 1, 0).over(
        partition_by=ChapterVersion.chapter_id, order_by=ChapterVersion.version
    )
    revisions = (
        select(
            ChapterVersion.created_at.label("created_at"),
            (ChapterVersion.word_count - previous).label("change"),
        )
        .join(Chapter, Chapter.id == ChapterVersion.chapter_id)
        .where(Chapter.work_id == work.id)
        .subquery()
    )
    rows = db.execute(
        select(func.date(revisions.c.created_at), func.sum(revisions.c.change))
        .where(revisions.c.created_at >= datetime.combine(start, datetime.min.time(), UTC))
        .group_by(func.date(revisions.c.created_at))
    ).all()
    changes = {day: int(change) for day, change in rows}
    return [
        {"date": (day := start + timedelta(days=i)).isoformat(), "change": changes.get(day, 0)}
        for i in range(30)
    ]


@router.post("/{work_id}/import", response_model=ChapterView)
def import_chapter(
    db: DB, work: Write, file: UploadFile, volume_id: int | None = Form(None, ge=1, le=2**31 - 1)
):
    title, content = import_file(file)
    return create_chapter(
        db,
        work,
        ChapterInput(
            title=title.strip()[:200] or "未命名章节", content=content, volume_id=volume_id
        ),
    )


@router.get("/{work_id}/chapters/{chapter_id}/export")
def export_chapter(
    db: DB, work: Read, chapter_id: int, format: Literal["md", "docx"], mark_assistance: bool = True
):
    chapter = get_item(db, Chapter, work.id, chapter_id)
    version = db.get(ChapterVersion, (chapter.id, chapter.version))
    content = chapter.content
    if mark_assistance and version and version.generated_by_run_id:
        label = {
            "type": "paragraph",
            "content": [{"type": "text", "text": "本版本含 AI 辅助创作内容"}],
        }
        content = {**content, "content": [label, *content["content"]]}
    if format == "md":
        data = markdown(content).encode()
        media_type = "text/markdown"
    else:
        data = export_docx(content)
        media_type = "application/vnd.openxmlformats-officedocument.wordprocessingml.document"
    filename = quote(f"{chapter.title}.{format}", safe="")
    return Response(
        data,
        media_type=media_type,
        headers={"Content-Disposition": f"attachment; filename*=UTF-8''{filename}"},
    )

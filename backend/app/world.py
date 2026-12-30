from datetime import datetime
from html import escape
from math import isfinite
from typing import Annotated, Literal

from fastapi import APIRouter, HTTPException, Response
from pydantic import BaseModel, Field, StringConstraints, model_validator
from sqlalchemy import or_, select
from sqlalchemy.orm import Session

from .models import Chapter, Entry, Relation
from .works import DB, ItemId, Read, Revision, Title, Write, get_item, update

router = APIRouter(prefix="/works/{work_id}", tags=["世界观与剧情"])
Kind = Literal[
    "character",
    "state",
    "place",
    "nation",
    "organization",
    "item",
    "ability",
    "rule",
    "custom",
    "event",
    "plot",
    "foreshadow",
    "growth",
    "knowledge",
    "scene",
    "storyboard",
    "screenplay",
]
Status = Literal["draft", "canon"]
REFERENCES = {
    "scene_id": "scene",
    "scene_ids": "scene",
    "character_id": "character",
    "event_id": "event",
    "place_id": "place",
    "plot_id": "plot",
    "item_id": "item",
    "owner_id": None,
    "character_ids": "character",
    "requires_knowledge_ids": "knowledge",
    "violates_rule_ids": "rule",
    "contradicts_event_ids": "event",
}


def validate_json(value, depth=0):
    if depth > 20:
        raise ValueError("设定数据嵌套过深")
    if isinstance(value, dict):
        for key, item in value.items():
            validate_json(key, depth + 1)
            validate_json(item, depth + 1)
    elif isinstance(value, list):
        for item in value:
            validate_json(item, depth + 1)
    elif isinstance(value, str):
        if "\x00" in value or any("\ud800" <= c <= "\udfff" for c in value):
            raise ValueError("设定数据含非法字符")
    elif type(value) is int and abs(value) > 2**53 - 1:
        raise ValueError("整数超出安全范围")
    elif isinstance(value, float) and not isfinite(value):
        raise ValueError("数值须为有限数")


class Note(BaseModel):
    body: str = Field(default="", max_length=200_000, pattern=r"^[^\x00]*$")
    status: Status = "draft"
    chapter_id: ItemId | None = None


class EntryInput(Note):
    kind: Kind
    title: Title
    category: str = Field(default="", max_length=80, pattern=r"^[^\x00]*$")
    data: dict = Field(default_factory=dict)

    @model_validator(mode="after")
    def check_data(self):
        validate_json(self.data)
        if self.kind == "screenplay":
            scene_ids = self.data.get("scene_ids", [])
            if not isinstance(scene_ids, list) or len({str(value) for value in scene_ids}) != len(
                scene_ids
            ):
                raise ValueError("剧本场次须为不重复的场景列表")
        speed = self.data.get("max_speed_kmh")
        if speed is not None and (type(speed) not in (int, float) or speed <= 0):
            raise ValueError("最高速度必须为正数")
        if self.kind == "storyboard":
            shots = self.data.get("shots", [])
            if not isinstance(shots, list):
                raise ValueError("镜头须为数组")
            for index, shot in enumerate(shots, 1):
                if not isinstance(shot, dict) or shot.get("number") != index:
                    raise ValueError("镜头序号必须连续")
                for key in ("shot_size", "excerpt", "sound", "camera"):
                    if key in shot and not isinstance(shot[key], str):
                        raise ValueError(f"{key} 必须为文本")
                length = shot.get("duration_seconds")
                if length is not None and (type(length) not in (int, float) or length < 0):
                    raise ValueError("镜头时长必须为非负数")
                if shot.get("subject_position", "center") not in ("left", "center", "right"):
                    raise ValueError("主体位置无效")
        if self.kind == "foreshadow" and self.data.get("stage", "planted") not in (
            "planted",
            "developing",
            "resolved",
        ):
            raise ValueError("伏笔阶段无效")
        for field in ("world_time", "end_time"):
            if self.data.get(field) is not None:
                value = self.data[field]
                if not isinstance(value, str):
                    raise ValueError("时间须为 ISO 8601 字符串")
                datetime.fromisoformat(value)
        for field, limit in (("latitude", 90), ("longitude", 180)):
            value = self.data.get(field)
            if value is not None and (
                type(value) not in (int, float) or not -limit <= value <= limit
            ):
                raise ValueError("地点坐标无效")
        return self


class EntryUpdate(EntryInput, Revision):
    pass


class EntryView(EntryUpdate):
    id: int
    updated_at: datetime


class RelationInput(Note):
    source_id: ItemId
    target_id: ItemId
    label: Annotated[
        str,
        StringConstraints(
            strip_whitespace=True, min_length=1, max_length=100, pattern=r"^[^\x00]+$"
        ),
    ]


class RelationUpdate(RelationInput, Revision):
    pass


class RelationView(RelationUpdate):
    id: int
    updated_at: datetime


def references(data):
    for field, kind in REFERENCES.items():
        value = data.get(field)
        if value is None:
            continue
        ids = value if field.endswith("_ids") else [value]
        if not isinstance(ids, list) or any(
            type(item) is not int or not 0 < item <= 2**31 - 1 for item in ids
        ):
            raise HTTPException(422, f"关联字段 {field} 无效")
        for item in ids:
            yield item, kind


def validate_entry(db: Session, work_id: int, payload: EntryInput):
    for chapter_id in (payload.chapter_id, payload.data.get("resolved_chapter_id")):
        if chapter_id is not None:
            if type(chapter_id) is not int or not 0 < chapter_id <= 2**31 - 1:
                raise HTTPException(422, "章节关联无效")
            get_item(db, Chapter, work_id, chapter_id)
    for item_id, kind in references(payload.data):
        item = get_item(db, Entry, work_id, item_id)
        if kind and item.kind != kind:
            raise HTTPException(422, "关联的设定类型不匹配")


@router.get("/screenplays/{entry_id}/export")
def export_screenplay(db: DB, work: Read, entry_id: int, format: Literal["md", "docx"] = "md"):
    from urllib.parse import quote

    from .documents import export_docx, markdown

    script = get_item(db, Entry, work.id, entry_id)
    if script.kind != "screenplay":
        raise HTTPException(404, "找不到剧本")

    def paragraph(text):
        return (
            {"type": "paragraph", "content": [{"type": "text", "text": text}]}
            if text
            else {"type": "paragraph"}
        )

    def heading(text, level):
        return {
            "type": "heading",
            "attrs": {"level": level},
            "content": [{"type": "text", "text": text}],
        }

    blocks = [heading(script.title, 1)]
    if script.body:
        blocks.extend(paragraph(line) for line in script.body.splitlines())
    for scene_id in script.data.get("scene_ids", []):
        scene = get_item(db, Entry, work.id, scene_id)
        if scene.kind != "scene":
            raise HTTPException(422, "关联条目须为场景")
        place_id = scene.data.get("place_id")
        place = get_item(db, Entry, work.id, place_id).title if place_id else "未定地点"
        time = scene.data.get("time") or "未定时间"
        blocks.append(heading(f"{scene.title} · {place} · {time}", 2))
        for value in (scene.data.get("action"), scene.body, scene.data.get("dialogue")):
            if value:
                blocks.extend(paragraph(line) for line in str(value).splitlines())
    doc = {"type": "doc", "content": blocks}
    data = markdown(doc).encode() if format == "md" else export_docx(doc)
    media = (
        "text/markdown"
        if format == "md"
        else "application/vnd.openxmlformats-officedocument.wordprocessingml.document"
    )
    filename = quote(f"{script.title}.{format}", safe="")
    return Response(
        data,
        media_type=media,
        headers={"Content-Disposition": f"attachment; filename*=UTF-8''{filename}"},
    )


@router.get("/storyboards/{entry_id}/sheet")
def storyboard_sheet(db: DB, work: Read, entry_id: int):
    from urllib.parse import quote

    board = get_item(db, Entry, work.id, entry_id)
    if board.kind != "storyboard":
        raise HTTPException(404, "找不到分镜")
    shots = board.data.get("shots", [])
    if len(shots) > 200:
        raise HTTPException(422, "分镜画板最多支持 200 个镜头")
    height = 64 + max(1, (len(shots) + 2) // 3) * 240
    parts = [
        f'<svg xmlns="http://www.w3.org/2000/svg" width="960" height="{height}" viewBox="0 0 960 {height}">',
        '<rect width="100%" height="100%" fill="#f7f7f2"/>',
        f'<text x="24" y="38" font-size="22" fill="#243834">{escape(board.title)}</text>',
    ]
    for index, shot in enumerate(shots):
        x, y = 24 + (index % 3) * 308, 60 + (index // 3) * 240
        parts.append(f'<g transform="translate({x} {y})">')
        parts.append('<rect width="292" height="224" rx="8" fill="white" stroke="#b9c8be"/>')
        parts.append('<rect x="10" y="10" width="272" height="100" rx="4" fill="#e3ece5"/>')
        # A framing guide gives the author a visual starting point for each shot.
        size = str(shot.get("shot_size") or "")
        radius = 20 if "特写" in size else 13 if "近" in size else 8 if "中" in size else 5
        center = {"left": 65, "center": 146, "right": 225}.get(shot.get("subject_position"), 146)
        parts.append(f'<circle cx="{center}" cy="42" r="{radius}" fill="#668578"/>')
        parts.append(
            f'<path d="M {center - radius} 92 L {center - radius} 65 Q {center} 49 {center + radius} 65 L {center + radius} 92 Z" fill="#668578"/>'
        )
        parts.append('<path d="M 18 94 H 274" stroke="#a3b6a9" fill="none"/>')
        label = f"镜头 {index + 1} · {shot.get('shot_size') or '景别未定'}"
        parts.append(f'<text x="20" y="35" font-size="16" fill="#23604e">{escape(label)}</text>')
        caption = str(shot.get("camera") or "机位待定")
        parts.append(
            f'<text x="20" y="60" font-size="13" fill="#435d50">{escape(caption[:28])}</text>'
        )
        excerpt = str(shot.get("excerpt") or "")
        lines = [excerpt[start : start + 20] for start in range(0, min(len(excerpt), 80), 20)]
        for line_number, line in enumerate(lines):
            parts.append(
                f'<text x="12" y="{130 + line_number * 18}" font-size="13" fill="#243834">{escape(line)}</text>'
            )
        parts.append("</g>")
    parts.append("</svg>")
    filename = quote(f"{board.title}.svg", safe="")
    return Response(
        "".join(parts),
        media_type="image/svg+xml",
        headers={
            "Content-Disposition": f"attachment; filename*=UTF-8''{filename}",
            "Content-Security-Policy": "default-src 'none'; sandbox",
        },
    )


def create_entry(db: Session, work_id: int, entry: EntryInput) -> Entry:
    validate_entry(db, work_id, entry)
    item = Entry(work_id=work_id, **entry.model_dump())
    db.add(item)
    db.flush()
    return item


@router.get("/entries", response_model=list[EntryView])
def entries(db: DB, work: Read, kind: Kind | None = None, status: Status | None = None):
    statement = select(Entry).where(Entry.work_id == work.id)
    if kind:
        statement = statement.where(Entry.kind == kind)
    if status:
        statement = statement.where(Entry.status == status)
    return db.scalars(statement.order_by(Entry.id)).all()


@router.post("/entries", response_model=EntryView)
def add_entry(db: DB, work: Write, payload: EntryInput):
    return create_entry(db, work.id, payload)


@router.get("/entries/{entry_id}", response_model=EntryView)
def entry_details(db: DB, work: Read, entry_id: int):
    return get_item(db, Entry, work.id, entry_id)


@router.put("/entries/{entry_id}", response_model=EntryView)
def edit_entry(db: DB, work: Write, entry_id: int, payload: EntryUpdate):
    item = get_item(db, Entry, work.id, entry_id)
    if item.kind != payload.kind:
        raise HTTPException(422, "已有条目的类型不能更改")
    validate_entry(db, work.id, payload)
    return update(db, item, payload)


@router.delete("/entries/{entry_id}", status_code=204)
def delete_entry(db: DB, work: Write, entry_id: int):
    item = get_item(db, Entry, work.id, entry_id)
    relation = db.scalar(
        select(Relation.id)
        .where(
            Relation.work_id == work.id,
            or_(Relation.source_id == entry_id, Relation.target_id == entry_id),
        )
        .limit(1)
    )
    if relation:
        raise HTTPException(409, "请先删除关联关系")
    for data in db.scalars(
        select(Entry.data).where(Entry.work_id == work.id, Entry.id != entry_id)
    ):
        if any(ref == entry_id for ref, _ in references(data)):
            raise HTTPException(409, "请先解除其他条目中的引用")
    db.delete(item)


def validate_relation(db, work, payload):
    get_item(db, Entry, work.id, payload.source_id)
    get_item(db, Entry, work.id, payload.target_id)
    if payload.chapter_id is not None:
        get_item(db, Chapter, work.id, payload.chapter_id)


@router.get("/relations", response_model=list[RelationView])
def relations(db: DB, work: Read):
    return db.scalars(
        select(Relation).where(Relation.work_id == work.id).order_by(Relation.id)
    ).all()


@router.post("/relations", response_model=RelationView)
def add_relation(db: DB, work: Write, payload: RelationInput):
    validate_relation(db, work, payload)
    item = Relation(work_id=work.id, **payload.model_dump())
    db.add(item)
    db.flush()
    return item


@router.put("/relations/{relation_id}", response_model=RelationView)
def edit_relation(db: DB, work: Write, relation_id: int, payload: RelationUpdate):
    item = get_item(db, Relation, work.id, relation_id)
    validate_relation(db, work, payload)
    return update(db, item, payload)


@router.delete("/relations/{relation_id}", status_code=204)
def delete_relation(db: DB, work: Write, relation_id: int):
    db.delete(get_item(db, Relation, work.id, relation_id))

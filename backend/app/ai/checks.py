"""Deterministic checks on authored facts. Missing fields are not inferred."""

from collections import defaultdict
from datetime import UTC, datetime
from math import asin, cos, radians, sin, sqrt

from sqlalchemy import select
from sqlalchemy.orm import Session

from app.models import Entry


def timestamp(value: object) -> datetime | None:
    if not isinstance(value, str):
        return None
    try:
        moment = datetime.fromisoformat(value)
        return moment.replace(tzinfo=UTC) if moment.tzinfo is None else moment
    except ValueError:
        return None


def distance_km(a: Entry, b: Entry) -> float | None:
    try:
        lat1, lon1, lat2, lon2 = [
            radians(float(row.data[field])) for row in (a, b) for field in ("latitude", "longitude")
        ]
    except (KeyError, TypeError, ValueError, OverflowError):
        return None
    if max(abs(lat1), abs(lat2)) > radians(90) or max(abs(lon1), abs(lon2)) > radians(180):
        return None
    arc = sin((lat2 - lat1) / 2) ** 2 + cos(lat1) * cos(lat2) * sin((lon2 - lon1) / 2) ** 2
    return 12742 * asin(sqrt(max(0, min(1, arc))))


def ids(value: object) -> list[int]:
    return [i for i in value if type(i) is int] if isinstance(value, list) else []


def check(db: Session, work_id: int) -> list[dict]:
    entries = {
        row.id: row
        for row in db.scalars(
            select(Entry)
            .where(Entry.work_id == work_id, Entry.status == "canon")
            .order_by(Entry.id)
        )
    }
    findings = []

    def report(code: str, description: str, *rows: Entry):
        findings.append(
            {
                "code": code,
                "description": description,
                "entities": [r.id for r in rows],
                "sources": [
                    {
                        "kind": r.kind,
                        "id": r.id,
                        "title": r.title,
                        "excerpt": r.body[:700],
                        "revision": r.version,
                        "chapter_id": r.chapter_id,
                    }
                    for r in rows
                ],
            }
        )

    states = {}
    owners = {}
    movements = defaultdict(list)
    event_times = {
        e.id: timestamp(e.data.get("world_time")) for e in entries.values() if e.kind == "event"
    }
    for entry in entries.values():
        data = entry.data
        if entry.kind == "foreshadow" and data.get("stage", "planted") in {"planted", "developing"}:
            report("foreshadow", "伏笔尚未回收", entry)
        if entry.kind == "state":
            key = (data.get("character_id"), data.get("event_id"))
            if all(type(i) is int for i in key):
                earlier = states.setdefault(key, entry)
                for field in ("status", "place_id"):
                    if (
                        field in data
                        and field in earlier.data
                        and data[field] != earlier.data[field]
                    ):
                        report("state", f"同一事件的人物状态冲突（{field}）", earlier, entry)
        if entry.kind != "event":
            continue
        start = event_times[entry.id]
        end = timestamp(data.get("end_time")) or start
        if start and end and start > end:
            report("timeline", "事件结束时间早于开始时间", entry)
            continue
        for rule_id in ids(data.get("violates_rule_ids")):
            if rule_id in entries and entries[rule_id].kind == "rule":
                report("rule", "事件标注违反世界规则", entry, entries[rule_id])
        for event_id in ids(data.get("contradicts_event_ids")):
            if event_id in event_times and event_id != entry.id:
                report("event", "事件标注与另一事件矛盾", entry, entries[event_id])
        for knowledge_id in ids(data.get("requires_knowledge_ids")):
            knowledge = entries.get(knowledge_id)
            if not knowledge or knowledge.kind != "knowledge":
                continue
            acquired = event_times.get(knowledge.data.get("event_id"))
            if start and acquired and start < acquired:
                report("knowledge", "事件发生时人物尚未取得所需信息", entry, knowledge)
        item = data.get("item_id")
        owner = data.get("owner_id")
        if start and type(item) is int and type(owner) is int:
            earlier = owners.setdefault((item, start), entry)
            if earlier.data.get("owner_id") != owner:
                report("ownership", "同一时刻物品有不同归属", earlier, entry)
        place = data.get("place_id")
        if start and type(place) is int and place in entries:
            for character in set(ids(data.get("character_ids"))):
                movements[character].append((start, end, entry, entries[place]))
    for events in movements.values():
        events.sort(key=lambda event: event[0])
        previous = None
        for start, end, later, b in events:
            if previous is None:
                previous = (end, later, b)
                continue
            previous_end, earlier, a = previous
            if end > previous_end:
                previous = (end, later, b)
            if a.id == b.id:
                continue
            hours = (start - previous_end).total_seconds() / 3600
            distance = distance_km(a, b)
            speed = later.data.get("max_speed_kmh")
            if hours <= 0:
                report("location", "同一人物在重叠时间出现在不同地点", earlier, later)
            elif distance and type(speed) in (float, int) and 0 < speed < distance / hours:
                report(
                    "distance",
                    f"行动距离约 {distance:.1f} km，超过指定速度可达范围",
                    earlier,
                    later,
                )
    return findings

"""Work-scoped, revision-aware index and read-only retrieval tools."""

import re
from collections import Counter
from collections.abc import Iterator
from hashlib import blake2s, sha256
from math import log1p, sqrt

from sqlalchemy import select
from sqlalchemy.orm import Session, defer

from app.models import Chapter, Entry, Relation, Volume, Work
from app.world import references

from .models import Chunk, Memory, SemanticIndex

NON_ENTITIES = {"chapter", "paragraph", "work", "volume", "memory", "relation"}


def tokens(text: str) -> list[str]:
    words = []
    for word in re.findall(r"[\u3400-\u9fff]+|[^\W\u3400-\u9fff]+", text.casefold()):
        if "\u3400" <= word[0] <= "\u9fff":
            words.extend(word)
            words.extend(word[i : i + 2] for i in range(len(word) - 1))
        else:
            words.append(word)
    return words


def local_vector(text: str) -> list[float]:
    """Offline feature hashing. Semantic embeddings use a separate column."""
    vector = [0.0] * 384
    for word, count in Counter(tokens(text)).items():
        digest = blake2s(word.encode(), digest_size=4).digest()
        index = int.from_bytes(digest, "big") % len(vector)
        vector[index] += log1p(count) * (1 if digest[0] & 1 else -1)
    length = sqrt(sum(x * x for x in vector))
    if not length:
        vector[-1] = 1.0
        return vector
    return [x / length for x in vector]


def text_of(node: dict) -> str:
    if node.get("type") == "hardBreak":
        return "\n"
    return node.get("text", "") + "".join(text_of(n) for n in node.get("content", []))


def passages(db: Session, work: Work) -> Iterator[tuple]:
    yield "work", work.id, 0, work.version, work.title, None, work.outline
    volumes = db.scalars(select(Volume).where(Volume.work_id == work.id))
    for volume in volumes:
        yield "volume", volume.id, 0, volume.version, volume.title, None, volume.outline
    chapters = db.scalars(select(Chapter).where(Chapter.work_id == work.id))
    for chapter in chapters:
        yield "chapter", chapter.id, 0, chapter.version, chapter.title, chapter.id, chapter.outline
        for number, node in enumerate(chapter.content.get("content", []), 1):
            yield (
                "paragraph",
                chapter.id,
                number,
                chapter.version,
                chapter.title,
                chapter.id,
                text_of(node),
            )
    entries = db.scalars(select(Entry).where(Entry.work_id == work.id, Entry.status == "canon"))
    titles = {}
    for entry in entries:
        titles[entry.id] = entry.title
        yield entry.kind, entry.id, 0, entry.version, entry.title, entry.chapter_id, entry.body
    relations = db.scalars(
        select(Relation).where(Relation.work_id == work.id, Relation.status == "canon")
    )
    for row in relations:
        if row.source_id in titles and row.target_id in titles:
            title = f"{titles[row.source_id]} {row.label} {titles[row.target_id]}"
            yield "relation", row.id, 0, row.version, title, row.chapter_id, row.body
    for memory in db.scalars(select(Memory).where(Memory.work_id == work.id)):
        yield "memory", memory.id, 0, 1, "长期记忆", None, memory.text


def refresh_index(db: Session, work_id: int) -> None:
    # A single transaction owns each work's index refresh. Reads never reuse stale drafts.
    work = db.scalar(select(Work).where(Work.id == work_id).with_for_update())
    previous = {
        (row.kind, row.ref, row.paragraph, row.part): row
        for row in db.scalars(
            select(Chunk)
            .options(defer(Chunk.vector), defer(Chunk.semantic))
            .where(Chunk.work_id == work.id)
        )
    }
    changed = False
    for kind, ref, paragraph, revision, title, chapter_id, body in passages(db, work):
        body = body or ""
        if kind == "paragraph" and not body.strip():
            continue
        for offset in range(0, max(1, len(body)), 700):
            excerpt = body[offset : offset + 700]
            key = (kind, ref, paragraph, offset)
            row = previous.pop(key, None)
            if row is None:
                row = Chunk(work_id=work.id, kind=kind, ref=ref, paragraph=paragraph, part=offset)
                db.add(row)
            # Revision is tracked separately for citations. An unchanged embedding
            # input should remain reusable when another paragraph is edited.
            if row.source_hash is None or row.title != title or row.excerpt != excerpt:
                changed = True
                row.source_hash = sha256(f"{title}\0{revision}\0{excerpt}".encode()).hexdigest()
            if row.title != title or row.excerpt != excerpt:
                row.vector = local_vector(title + " " + excerpt)
                row.semantic = None
                row.embedding_model = None
            row.title, row.excerpt = title, excerpt
            row.revision, row.chapter_id = revision, chapter_id
    for stale in previous.values():
        changed = True
        db.delete(stale)
    if changed:
        for index in db.scalars(
            select(SemanticIndex).where(
                SemanticIndex.work_id == work_id, SemanticIndex.status == "ready"
            )
        ):
            index.status = "stale"
    db.flush()


def search(
    db: Session, work_id: int, query: str, limit: int = 8, *, semantic: list[float] | None = None
) -> list[dict]:
    terms = set(tokens(query))
    refresh_index(db, work_id)
    if not terms:
        return []
    distance = Chunk.vector.cosine_distance(local_vector(query))
    rows = db.execute(
        select(Chunk, distance)
        .options(defer(Chunk.vector), defer(Chunk.semantic))
        .where(Chunk.work_id == work_id)
    ).all()
    from . import semantic as semantic_index

    semantic_scores = semantic_index.scores(db, work_id, semantic) if semantic is not None else {}
    counts = Counter()
    documents = []
    for row, delta in rows:
        words = Counter(tokens(row.title + " " + row.excerpt))
        counts.update(terms.intersection(words))
        documents.append((row, delta, words))
    scores = []
    for row, delta, words in documents:
        common = terms.intersection(words)
        if not common and row.id not in semantic_scores:
            continue
        lexical = sum(
            log1p(len(rows) / counts[word]) * words[word] / (1 + words[word]) for word in common
        ) / len(terms)
        exact = query.casefold() in (row.title + " " + row.excerpt).casefold()
        semantic_score = 1 - semantic_scores.get(row.id, 1)
        scores.append((lexical + (1 - delta) * 0.4 + int(exact) + semantic_score, row))
    scores.sort(key=lambda pair: (-pair[0], pair[1].id))
    results = [row.source() for _, row in scores[:limit]]
    if not results:
        return []
    # Expand one hop from recognized formal entities, keeping the original matches first.
    entities = {row.ref for _, row in scores[:limit] if row.kind not in NON_ENTITIES}
    if not entities:
        return results
    neighbors = set()
    entries = db.scalars(
        select(Entry).where(Entry.work_id == work_id, Entry.status == "canon")
    ).all()
    for entry in entries:
        linked = {ref for ref, _ in references(entry.data)}
        if entry.id in entities:
            neighbors.update(linked)
        elif linked & entities:
            neighbors.add(entry.id)
    for relation in db.scalars(
        select(Relation).where(
            Relation.work_id == work_id,
            Relation.status == "canon",
        )
    ):
        if relation.source_id in entities or relation.target_id in entities:
            neighbors.update((relation.source_id, relation.target_id))
    for row, _ in sorted(rows, key=lambda pair: pair[0].id):
        if row.ref in neighbors - entities and row.kind not in NON_ENTITIES and row.part == 0:
            results.append(row.source())
            if len(results) == limit + 4:
                break
    facts = {entry.id: entry.data for entry in entries}
    for source in results:
        if source["kind"] not in NON_ENTITIES:
            source["data"] = facts.get(source["id"], {})
    return results

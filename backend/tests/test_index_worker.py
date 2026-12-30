from test_studio import chapter, edit

from app.ai import index_worker, provider
from app.ai.models import IndexPolicy
from app.db import SessionLocal


def test_opt_in_worker_incremental_and_revocation(studio, author, monkeypatch):
    client, work = studio
    path, item = chapter(client, work, "林汐敲响铜钟。")
    monkeypatch.setenv("STUDIO_EMBEDDING_BASE_URL", "http://127.0.0.1:9999/v1")
    monkeypatch.setenv("STUDIO_EMBEDDING_MODEL", "test")
    monkeypatch.setenv("STUDIO_EMBEDDING_REVISION", "v1")
    batches = []

    def embed(texts):
        batches.append(len(texts))
        return [[1.0, 0.0] for _ in texts]

    monkeypatch.setattr(provider, "embed", embed)
    config = client.get(work + "/ai/config").json()
    destination = config["index_identity"]
    assert not client.get(work + "/ai/indexes/auto").json()["enabled"]
    assert (
        author()
        .post(work + "/ai/indexes/auto", json={"destination": destination, "enabled": True})
        .status_code
        == 404
    )
    index_worker.tick()
    assert not batches
    assert client.post(
        work + "/ai/indexes/auto", json={"destination": destination, "enabled": True}
    ).is_success
    work_id = int(work.split("/")[-1])

    def due():
        with SessionLocal.begin() as db:
            db.get(IndexPolicy, work_id).next_attempt = None

    for _ in range(3):
        due()
        index_worker.tick()
    assert batches and client.get(work + "/ai/indexes").json()[0]["status"] == "ready"
    assert client.put(path, json=edit(item, "林汐敲响银钟。")).is_success
    due()
    index_worker.tick()
    assert len(batches) >= 2
    assert client.post(
        work + "/ai/indexes/auto", json={"destination": "", "enabled": False}
    ).is_success
    count = len(batches)
    index_worker.tick()
    assert len(batches) == count


def test_worker_reuses_unchanged_paragraphs(studio, monkeypatch):
    client, work = studio
    path, item = chapter(client, work, "林汐敲响铜钟。")
    payload = edit(item, item["title"])
    payload["content"]["content"].append(
        {"type": "paragraph", "content": [{"type": "text", "text": "渡船停在岸边。"}]}
    )
    item = client.put(path, json=payload).json()
    monkeypatch.setenv("STUDIO_EMBEDDING_BASE_URL", "http://127.0.0.1:9999/v1")
    monkeypatch.setenv("STUDIO_EMBEDDING_MODEL", "test")
    monkeypatch.setenv("STUDIO_EMBEDDING_REVISION", "v1")
    batches = []

    def embed(texts):
        batches.extend(texts)
        return [[1.0, 0.0] for _ in texts]

    monkeypatch.setattr(provider, "embed", embed)
    identity = client.get(work + "/ai/config").json()["index_identity"]
    assert client.post(
        work + "/ai/indexes/auto", json={"destination": identity, "enabled": True}
    ).is_success
    work_id = int(work.split("/")[-1])

    def tick():
        with SessionLocal.begin() as db:
            db.get(IndexPolicy, work_id).next_attempt = None
        index_worker.tick()

    tick()
    tick()
    batches.clear()
    payload = edit(item, item["title"])
    payload["content"]["content"][0]["content"][0]["text"] = "林汐敲响银钟。"
    assert client.put(path, json=payload).is_success
    tick()
    assert len(batches) == 1
    assert "银钟" in batches[0]
    client.post(work + "/ai/indexes/auto", json={"destination": "", "enabled": False})

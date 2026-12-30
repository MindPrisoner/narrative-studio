import json

from test_ai import run
from test_studio import chapter, edit

from app.ai import provider


def test_context_selection_is_scoped_and_revalidated(studio, author, monkeypatch):
    client, work = studio
    chapter_path, item = chapter(client, work, "林汐敲响铜钟。")
    monkeypatch.setenv("STUDIO_LLM_MODEL", "test")
    monkeypatch.setenv("STUDIO_LLM_BASE_URL", "http://127.0.0.1:9999/v1")
    task = {"role": "plot", "prompt": "铜钟", "chapter_id": item["id"], "external": True}
    preview = client.post(work + "/ai/context", json=task)
    assert preview.is_success
    data = preview.json()
    assert data["sources"]
    assert author().post(work + "/ai/context", json=task).status_code == 404
    selection = {
        "sources": [data["sources"][0]["key"]],
        "history": [],
        "outline": False,
        "work_digest": data["work_digest"],
    }
    seen = []

    def model(messages):
        seen.append(json.loads(messages[-2]["content"]))
        return iter(['{"findings":[{"kind":"suggestion","text":"钟声引来访客","evidence":[1]}]}'])

    monkeypatch.setattr(provider, "chat", model)
    _, result = run(
        client,
        work,
        "plot",
        "铜钟",
        chapter_id=item["id"],
        external=True,
        context_selection=selection,
    )
    assert result["status"] == "completed"
    assert len(seen[0]["sources"]) == 1 and seen[0]["outline"] == ""
    assert client.put(chapter_path, json=edit(item, "铜钟已经沉没。")).is_success
    _, stale = run(
        client,
        work,
        "plot",
        "铜钟",
        chapter_id=item["id"],
        external=True,
        context_selection=selection,
    )
    assert stale["status"] == "failed"
    assert len(seen) == 1

import json

import pytest
from test_studio import chapter, edit

from app.ai import provider


def run(client, work, role, prompt, **kwargs):
    response = client.post(work + "/ai/runs", json={"role": role, "prompt": prompt, **kwargs})
    assert response.status_code == 201, response.text
    path = work + "/ai/runs/" + str(response.json()["id"])
    events = client.post(path + "/stream")
    assert events.headers["content-type"].startswith("text/event-stream")
    records = [
        json.loads(line[6:]) for line in events.text.splitlines() if line.startswith("data: ")
    ]
    assert records[0]["status"] == "running"
    assert "event: done" in events.text
    return path, records[-1]


def test_retrieval_and_draft_removal(studio, author):
    client, work = studio
    path, data = chapter(client, work)
    query = work + "/ai/search?q=黎明"
    results = client.get(query).json()
    assert any(s["kind"] == "paragraph" and s["revision"] == 1 for s in results)
    assert author().get(query).status_code == 404
    data["content"]["content"][0]["content"][0]["text"] = "风停了"
    assert client.put(path, json=edit(data, "新章")).is_success
    assert not client.get(query).json()
    route = work + "/entries"
    item = client.post(route, json={"kind": "character", "title": "黎明", "status": "canon"}).json()
    assert client.get(query).json()[0]["id"] == item["id"]
    item["status"] = "draft"
    assert client.put(route + "/" + str(item["id"]), json=item).is_success
    assert not client.get(query).json()


def test_memory_and_cancel(studio, author):
    client, work = studio
    base = work + "/ai"
    path, proposal = run(client, work, "memory", "灯塔只在夜间亮起")
    assert proposal["status"] == "pending"
    assert not client.get(base + "/memories").json()
    assert author().post(path + "/approve").status_code == 404
    assert client.post(path + "/approve").is_success
    assert client.post(path + "/approve").status_code == 409
    assert client.get(base + "/search?q=灯塔").json()[0]["kind"] == "memory"
    memory = client.get(base + "/memories").json()[0]
    assert client.delete(base + "/memories/" + str(memory["id"])).status_code == 204
    assert not client.get(base + "/search?q=灯塔").json()
    task = client.post(base + "/runs", json={"role": "memory", "prompt": "船"}).json()
    uri = base + "/runs/" + str(task["id"])
    assert client.post(uri + "/cancel").json()["status"] == "cancelled"
    assert client.post(uri + "/resume").json()["status"] == "queued"
    assert "pending" in client.post(uri + "/stream").text
    assert client.post(uri + "/reject").json()["status"] == "rejected"


def test_local_checks_and_storyboard(studio):
    client, work = studio
    _, data = chapter(client, work)
    entry = client.post(
        work + "/entries",
        json={
            "kind": "foreshadow",
            "title": "怀表",
            "status": "canon",
            "chapter_id": data["id"],
        },
    ).json()
    _, result = run(client, work, "consistency", "检查伏笔")
    finding = result["findings"][0]
    assert finding["code"] == "foreshadow"
    assert finding["sources"][0]["id"] == entry["id"]
    assert finding["sources"][0]["chapter_id"] == data["id"]
    path, result = run(client, work, "storyboard", "分镜", chapter_id=data["id"])
    assert result["status"] == "pending" and "黎明" in result["output"]
    assert not client.get(work + "/entries?kind=storyboard").json()
    assert client.post(path + "/approve").is_success
    saved = client.get(work + "/entries?kind=storyboard").json()[0]
    assert saved["status"] == "canon"
    assert saved["data"]["chapter_version"] == 1
    assert saved["data"]["shots"][0]["paragraph"] == 1


@pytest.mark.parametrize("role", ["writer", "review"])
def test_model_approval_and_conflict(studio, monkeypatch, role):
    client, work = studio
    target, data = chapter(client, work)
    task = {"role": role, "prompt": "继续", "chapter_id": data["id"]}
    assert client.post(work + "/ai/runs", json=task).status_code == 409
    monkeypatch.setenv("STUDIO_LLM_MODEL", "test")
    monkeypatch.setenv("STUDIO_LLM_BASE_URL", "http://127.0.0.1:9999/v1")
    monkeypatch.setattr(provider, "chat", lambda messages: iter(["雾", "散了。"]))
    path, result = run(client, work, external=True, **task)
    assert result["status"] == "pending"
    assert client.get(target).json()["version"] == 1
    assert client.post(path + "/approve").status_code == 422
    assert client.post(path + "/approve", json={"body": "雾散了。", "version": 1}).is_success
    current = client.get(target).json()
    assert current["version"] == 2
    history = client.get(target + "/versions").json()
    assert history[0]["generated_by_run_id"] == result["id"]
    assert "AI 辅助创作内容" in client.get(target + "/export?format=md").text
    assert ("黎明" in str(current["content"])) == (role == "writer")
    assert "雾散了。" in str(current["content"])
    path, result = run(client, work, external=True, **task)
    assert client.put(target, json=edit(current, "修改稿")).is_success
    assert client.post(path + "/approve", json={"body": "过期稿", "version": 2}).status_code == 409
    assert client.get(target).json()["title"] == "修改稿"

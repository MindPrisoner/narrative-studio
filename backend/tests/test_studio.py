from concurrent.futures import ThreadPoolExecutor
from io import BytesIO
from threading import Barrier
from uuid import uuid4

import pytest
from docx import Document


def chapter(client, work, text="船在黎明前离开。"):
    result = client.post(
        work + "/chapters",
        json={
            "title": "第一章",
            "content": {
                "type": "doc",
                "content": [{"type": "paragraph", "content": [{"type": "text", "text": text}]}],
            },
        },
    )
    assert result.status_code in (200, 201), result.text
    data = result.json()
    return work + "/chapters/" + str(data["id"]), data


def edit(data, title):
    return {
        **{k: data[k] for k in ("volume_id", "outline", "position", "content", "version")},
        "title": title,
    }


def test_auth(client):
    creds = {"username": uuid4().hex, "password": uuid4().hex}
    assert client.get("/api/works").status_code == 401
    assert (
        client.post("/api/auth/register", json=creds, headers={"X-Studio": ""}).status_code == 403
    )
    register = client.post("/api/auth/register", json=creds)
    assert register.is_success
    cookie = register.headers["set-cookie"].lower()
    assert all(item in cookie for item in ["httponly", "secure", "samesite=strict"])
    assert "no-store" in register.headers["cache-control"]
    assert client.post("/api/auth/register", json=creds).status_code == 409
    assert client.post("/api/auth/logout").status_code == 204
    assert client.get("/api/auth/me").status_code == 401
    assert (
        client.post("/api/auth/login", json={**creds, "password": uuid4().hex}).status_code == 401
    )
    assert client.post("/api/auth/login", json=creds).is_success
    assert client.get("/api/auth/me").json()["username"] == creds["username"]


def test_isolation(studio, author):
    owner, work = studio
    other = author()
    path, data = chapter(owner, work)
    assert other.get("/api/works").json() == []
    for suffix in ("", "/chapters", "/chapters?q=船", "/entries", "/relations", "/stats"):
        assert other.get(work + suffix).status_code == 404
    for suffix in ("", "/versions", "/comments", "/export?format=md"):
        assert other.get(path + suffix).status_code == 404
    assert other.put(path, json=edit(data, "越权修改")).status_code == 404
    assert other.delete(work).status_code == 404
    assert owner.get(path).json()["title"] == "第一章"
    assert owner.delete(work).status_code == 204
    assert owner.get(path).status_code == 404


def test_concurrent_save_and_restore(studio):
    client, work = studio
    path, data = chapter(client, work)
    barrier = Barrier(2)

    def save(title):
        barrier.wait(timeout=10)
        return client.put(path, json=edit(data, title))

    with ThreadPoolExecutor(2) as pool:
        attempts = list(pool.map(save, ["甲稿", "乙稿"]))
    assert sorted(r.status_code for r in attempts) == [200, 409]
    latest = client.get(path).json()
    assert latest["version"] == 2
    assert latest["title"] == next(r.json()["title"] for r in attempts if r.is_success)
    restore = path + "/versions/1/restore"
    assert client.post(restore, json={"version": 1}).status_code == 409
    assert client.post(restore, json={"version": 2}).json()["title"] == "第一章"
    assert {v["version"] for v in client.get(path + "/versions").json()} == {1, 2, 3}
    assert client.get(path + "/versions/2").json()["title"] == latest["title"]


def test_comments_search_and_stats(studio):
    client, work = studio
    path, data = chapter(client, work)
    assert client.get(work + "/chapters?q=黎明").json()[0]["id"] == data["id"]
    assert client.get(work + "/chapters?q=灯塔").json() == []
    assert client.get(work + "/stats").json()["word_count"] == 7
    comment = client.post(
        path + "/comments", json={"quote": "黎明", "text": "检查时刻", "version": 1}
    )
    assert comment.is_success, comment.text
    target = path + "/comments/" + str(comment.json()["id"])
    assert client.put(target, json={"resolved": True}).json()["resolved"]
    assert client.delete(target).status_code == 204


@pytest.mark.parametrize("extension", ["md", "docx"])
def test_document_round_trip(studio, extension):
    client, work = studio
    path, data = chapter(client, work)
    result = client.get(path + "/export?format=" + extension)
    assert result.is_success and "attachment" in result.headers["content-disposition"]
    if extension == "docx":
        assert "黎明" in "\n".join(p.text for p in Document(BytesIO(result.content)).paragraphs)
    else:
        assert "黎明" in result.text
    imported = client.post(work + "/import", files={"file": ("航线." + extension, result.content)})
    assert imported.is_success, imported.text
    assert "黎明" in str(imported.json()["content"])
    assert imported.json()["id"] != data["id"]


def test_malformed_documents(studio):
    client, work = studio
    invalid = {"type": "doc", "content": [{"type": "script"}]}
    assert (
        client.post(work + "/chapters", json={"title": "坏文稿", "content": invalid}).status_code
        == 422
    )
    assert client.post(work + "/import", files={"file": ("bad.docx", b"bad")}).status_code in (
        400,
        422,
    )
    assert client.get(work + "/chapters").json() == []


def test_graph_and_cross_work_edges(studio):
    client, work = studio
    another = client.post("/api/works", json={"title": "山谷"}).json()
    other = "/api/works/" + str(another["id"])
    a = client.post(work + "/entries", json={"title": "林玥", "kind": "character"}).json()
    b = client.post(other + "/entries", json={"title": "沈远", "kind": "character"}).json()
    assert a["status"] == "draft"
    edge = {"source_id": a["id"], "target_id": b["id"], "label": "同伴"}
    assert client.post(work + "/relations", json=edge).status_code in (404, 422)
    target = client.post(work + "/entries", json={"title": "飞舟", "kind": "item"}).json()
    edge["target_id"] = target["id"]
    assert client.post(work + "/relations", json=edge).is_success
    assert len(client.get(work + "/relations").json()) == 1
    assert client.get(other + "/relations").json() == []


def test_reader_access_and_revocation(studio, author):
    owner, work = studio
    reader = author()
    profile = reader.get("/api/auth/me").json()
    path, data = chapter(owner, work)
    grant = work + "/readers"
    assert owner.post(grant, json={"username": profile["username"]}).json() == profile
    assert owner.get(grant).json() == [profile]
    assert reader.get("/api/works").json()[0]["is_owner"] is False
    assert reader.get(work).json()["is_owner"] is False
    assert reader.get(path).json() == data
    assert reader.get(path + "/export?format=md").is_success
    for suffix in ("/readers", "/ai/search?q=黎明", "/ai/runs", "/ai/memories"):
        assert reader.get(work + suffix).status_code == 404
    assert reader.put(path, json=edit(data, "改名")).status_code == 404
    assert reader.delete(work).status_code == 404
    assert owner.delete(grant + "/" + str(profile["id"])).status_code == 204
    assert reader.get(path).status_code == 404
    assert reader.get("/api/works").json() == []


def test_work_deletion_with_references(studio):
    client, work = studio
    path, data = chapter(client, work)
    entries = work + "/entries"
    a = client.post(entries, json={"title": "林玥", "kind": "character"}).json()
    b = client.post(
        entries, json={"title": "渡口", "kind": "place", "chapter_id": data["id"]}
    ).json()
    assert client.post(
        work + "/relations", json={"source_id": a["id"], "target_id": b["id"], "label": "居住"}
    ).is_success
    assert client.delete(path).status_code == 409
    assert client.delete(work).status_code == 204


def test_screenplay_and_storyboard_exports(studio, author):
    client, work = studio
    entries = work + "/entries"
    scene = client.post(
        entries,
        json={
            "kind": "scene",
            "title": "渡口",
            "body": "风吹过水面。",
            "data": {"time": "清晨", "action": "船靠岸。", "dialogue": "林玥：到了。"},
        },
    ).json()
    script = client.post(
        entries,
        json={
            "kind": "screenplay",
            "title": "雾港",
            "data": {"scene_ids": [scene["id"]]},
        },
    ).json()
    export = work + "/screenplays/" + str(script["id"]) + "/export"
    assert "船靠岸" in client.get(export).text
    assert client.get(export + "?format=docx").content.startswith(b"PK")
    assert author().get(export).status_code == 404
    assert client.delete(entries + "/" + str(scene["id"])).status_code == 409
    board = client.post(
        entries,
        json={
            "kind": "storyboard",
            "title": "镜头",
            "data": {
                "scene_id": scene["id"],
                "shots": [{"number": 1, "shot_size": "远景", "excerpt": "船 & 水"}],
            },
        },
    ).json()
    sheet = client.get(work + "/storyboards/" + str(board["id"]) + "/sheet")
    assert sheet.status_code == 200
    assert "船 &amp; 水" in sheet.text


def test_request_limits(client, monkeypatch):
    from uuid import uuid4

    from app.throttle import allow_auth_request

    monkeypatch.setenv("STUDIO_AUTH_REQUESTS_PER_MINUTE", "2")
    address = uuid4().hex
    assert allow_auth_request(address)
    assert allow_auth_request(address)
    assert not allow_auth_request(address)
    response = client.post(
        "/api/works",
        content=b"{}",
        headers={"Content-Type": "application/json", "Content-Length": str(9 * 1024 * 1024)},
    )
    assert response.status_code == 413

from test_studio import chapter, edit


def test_auto_save_and_checkpoint(studio):
    client, work = studio
    path, original = chapter(client, work)
    payload = {**edit(original, "草稿"), "save_kind": "auto"}
    saved = client.put(path, json=payload)
    assert saved.is_success
    current = saved.json()
    versions = client.get(path + "/versions").json()
    assert versions[0]["save_kind"] == "auto"
    assert versions[1]["save_kind"] == "manual"
    assert (
        client.post(path + "/checkpoint", json={"version": original["version"]}).status_code == 409
    )
    promoted = client.post(path + "/checkpoint", json={"version": current["version"]})
    assert promoted.is_success and promoted.json()["save_kind"] == "manual"
    assert client.get(path).json()["version"] == current["version"]
    assert client.put(path, json=payload).status_code == 409


def test_reorder_and_activity_are_scoped(studio, author):
    client, work = studio
    _, first = chapter(client, work)
    _, second = chapter(client, work, "潮水退去。")
    payload = {
        "order": [second["id"], first["id"]],
        "versions": {str(first["id"]): first["version"], str(second["id"]): second["version"]},
    }
    assert author().post(work + "/chapters/reorder", json=payload).status_code == 404
    assert client.post(work + "/chapters/reorder", json=payload).is_success
    assert client.post(work + "/chapters/reorder", json=payload).status_code == 409
    assert [c["id"] for c in client.get(work + "/chapters").json()] == payload["order"]
    activity = client.get(work + "/stats/activity")
    assert activity.is_success and len(activity.json()) == 30
    assert author().get(work + "/stats/activity").status_code == 404

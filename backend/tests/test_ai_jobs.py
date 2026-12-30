from threading import Event
from time import monotonic, sleep

import pytest

from app.ai import jobs, provider, runner
from app.ai.models import Run
from app.db import SessionLocal
from app.models import now


@pytest.mark.parametrize("cancel", [False, True])
def test_disconnect_and_cancel_do_not_overwrite(studio, monkeypatch, cancel):
    client, work = studio
    monkeypatch.setenv("STUDIO_LLM_MODEL", "test")
    monkeypatch.setenv("STUDIO_LLM_BASE_URL", "http://127.0.0.1:9999/v1")
    started, release, finished = Event(), Event(), Event()

    def slow_model(_):
        started.set()
        assert release.wait(5)
        try:
            yield "迟到的内容"
        finally:
            finished.set()

    monkeypatch.setattr(provider, "chat", slow_model)
    response = client.post(
        work + "/ai/runs", json={"role": "writer", "prompt": "原创", "external": True}
    )
    run_id = response.json()["id"]
    path = work + "/ai/runs/" + str(run_id)
    with SessionLocal.begin() as db:
        run = db.get(Run, run_id)
        run.status, run.updated_at = "running", now()
        db.flush()
        initial, timestamp = runner.snapshot(run), run.updated_at
    stream = jobs.events(run_id, initial, start=True, started_at=timestamp)
    assert "event: state" in next(stream)
    stream.close()
    assert started.wait(5)
    if cancel:
        assert client.post(path + "/cancel").json()["status"] == "cancelled"
        assert client.post(path + "/resume", json={"external": True}).json()["status"] == "queued"
    release.set()
    assert finished.wait(5)
    deadline = monotonic() + 5
    while monotonic() < deadline:
        state = client.get(path).json()
        if state["status"] != "running":
            break
        sleep(0.05)
    if cancel:
        assert state["status"] == "queued" and state["output"] == ""
    else:
        assert state["status"] == "completed" and state["output"] == "迟到的内容"

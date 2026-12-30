"""In-process execution with database-backed status and reconnectable event streams."""

import logging
import os
from concurrent.futures import ThreadPoolExecutor
from datetime import datetime
from time import monotonic, sleep

from app import model_settings
from app.db import SessionLocal

from . import runner
from .models import Run

logger = logging.getLogger(__name__)
LIMIT = min(4, max(1, int(os.getenv("STUDIO_AI_CONCURRENCY", "2"))))
executor = ThreadPoolExecutor(max_workers=LIMIT, thread_name_prefix="studio-ai")


def execute(run_id: int, started_at: datetime, settings: dict[str, str]):
    try:
        with SessionLocal() as db:
            run = db.get(Run, run_id)
            if not run or run.status != "running" or run.updated_at != started_at:
                return
        with model_settings.use(settings):
            for _ in runner.stream(run):
                pass
    except Exception as exc:  # noqa: BLE001 - never log model content or credentials
        logger.warning("Worker %d stopped (%s)", run_id, type(exc).__name__)


def events(
    run_id: int, initial: dict, *, start: bool, started_at: datetime, settings: dict | None = None
):
    if start:
        executor.submit(execute, run_id, started_at, settings or model_settings.current())
    yield runner.event("state", initial)
    offset = len(initial["output"])
    metadata = (initial["execution"], initial["traces"], initial["sources"])
    heartbeat = monotonic()
    while True:
        with SessionLocal() as db:
            run = db.get(Run, run_id)
            if not run:
                return
            state = runner.snapshot(run)
        output = state["output"]
        current_metadata = (state["execution"], state["traces"], state["sources"])
        if state["status"] == "running" and current_metadata != metadata:
            yield runner.event("state", state)
            metadata = current_metadata
            offset = len(output)
        if len(output) > offset:
            yield runner.event("delta", {"text": output[offset:]})
            offset = len(output)
        if state["status"] != "running":
            yield runner.event("done", state)
            return
        if monotonic() - heartbeat > 15:
            yield ": keepalive\n\n"
            heartbeat = monotonic()
        sleep(0.2)

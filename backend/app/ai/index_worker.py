"""Opt-in incremental indexing. Each batch rechecks the author's current consent."""

import logging
import os
from datetime import timedelta
from threading import Event, Thread

from sqlalchemy import or_, select, text

from app import model_settings
from app.db import SessionLocal, engine
from app.models import now

from . import provider, retrieval, semantic
from .models import IndexPolicy, SemanticIndex

logger = logging.getLogger(__name__)
LOCK_ID = 72819342


def tick():
    with model_settings.use(model_settings.load()):
        tick_with_settings()


def tick_with_settings():
    settings = provider.embedding_config()
    if not settings:
        return
    identity = semantic.identity(settings)
    with engine.connect() as lock:
        acquired = lock.scalar(text("SELECT pg_try_advisory_lock(:id)"), {"id": LOCK_ID})
        lock.commit()
        if not acquired:
            return
        try:
            with SessionLocal() as db:
                works = list(
                    db.scalars(
                        select(IndexPolicy.work_id)
                        .where(
                            IndexPolicy.enabled.is_(True),
                            IndexPolicy.identity == identity,
                            or_(
                                IndexPolicy.next_attempt.is_(None),
                                IndexPolicy.next_attempt <= now(),
                            ),
                        )
                        .limit(8)
                    )
                )
            for work_id in works:
                try:
                    with SessionLocal.begin() as db:
                        policy = db.get(IndexPolicy, work_id)
                        if not policy or not policy.enabled or policy.identity != identity:
                            continue
                        retrieval.refresh_index(db, work_id)
                        ready = db.scalar(
                            select(SemanticIndex.id).where(
                                SemanticIndex.work_id == work_id,
                                SemanticIndex.identity == identity,
                                SemanticIndex.status == "ready",
                            )
                        )
                    result = None
                    if not ready:
                        index = semantic.start(work_id)
                        # Consent can be revoked while an earlier batch is running.
                        with SessionLocal() as db:
                            policy = db.get(IndexPolicy, work_id)
                            if not policy or not policy.enabled or policy.identity != identity:
                                continue
                        result = semantic.step(work_id, index["id"])
                    complete = bool(ready or result and result["status"] == "ready")
                    with SessionLocal.begin() as db:
                        policy = db.get(IndexPolicy, work_id, with_for_update=True)
                        if policy and policy.enabled and policy.identity == identity:
                            policy.error = None
                            policy.next_attempt = now() + timedelta(seconds=60 if complete else 10)
                            if complete:
                                policy.last_success = now()
                except Exception as exc:  # noqa: BLE001 - never log source text or credentials
                    logger.warning("Background index %d failed (%s)", work_id, type(exc).__name__)
                    with SessionLocal.begin() as db:
                        policy = db.get(IndexPolicy, work_id, with_for_update=True)
                        if policy and policy.enabled:
                            policy.error = "后台索引失败，将在 5 分钟后重试"
                            policy.next_attempt = now() + timedelta(minutes=5)
        finally:
            lock.execute(text("SELECT pg_advisory_unlock(:id)"), {"id": LOCK_ID})
            lock.commit()


def start_worker():
    stop = Event()
    if os.getenv("STUDIO_INDEX_WORKER", "1") != "1":
        return stop, None

    def loop():
        while not stop.wait(10):
            try:
                tick()
            except Exception as exc:  # noqa: BLE001 - keep the worker alive
                logger.warning("Index worker stopped a cycle (%s)", type(exc).__name__)

    thread = Thread(target=loop, name="studio-index-worker", daemon=True)
    thread.start()
    return stop, thread

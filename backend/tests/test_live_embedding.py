"""Opt-in local model benchmark using an isolated test database and original text."""

import json
import os
import resource
from time import perf_counter

import pytest
from sqlalchemy import select

from app.ai import retrieval, semantic
from app.ai.models import Chunk
from app.db import SessionLocal

SAMPLES = [
    ("潮汐站", "潮汐站的铜钟每天涨潮时鸣响，守站人把齿轮浸在盐水里。"),
    ("玻璃温室", "玻璃温室里种着蓝叶蕨，夜间必须关闭照明，否则孢子会枯死。"),
    ("失踪船员", "船员阿苇在渡口留下红围巾，最后一次被看见时正向北走。"),
    ("通行凭证", "进入旧城要出示刻有三道纹路的石牌，纸质票据无效。"),
    ("山路封锁", "暴雨冲垮了山间吊桥，商队只能绕行东侧的石阶。"),
    ("医师承诺", "医师闻笛答应在冬至之前归还借来的银针。"),
    ("信号塔", "山顶信号塔用两短一长的灯光通知码头撤离。"),
    ("仓库钥匙", "仓库钥匙由账房保管，门锁被换过一次。"),
]
QUERIES = [
    ("什么装置会随海水上涨发声", 0),
    ("为什么夜里不能给植物开灯", 1),
    ("阿苇失踪前留下了什么", 2),
    ("怎样证明有资格进入老城", 3),
    ("桥断了商人走哪里", 4),
    ("谁要在冬至前还银针", 5),
    ("撤离码头的灯光暗号", 6),
    ("谁保管开仓库的钥匙", 7),
    ("哪处设施以水位上涨作为报时信号", 0),
    ("夜间继续点灯会有什么后果", 1),
    ("离队的人把围脖落在哪儿", 2),
    ("没有实物牌照能进城吗", 3),
    ("车队过不去时该改走哪条道", 4),
    ("哪位行医者曾答应节前交还诊具", 5),
    ("如何用灯语让船埠的人撤走", 6),
    ("换锁以后谁负责收着开门的东西", 7),
]


@pytest.mark.skipif(not os.getenv("STUDIO_LIVE_EMBEDDING_URL"), reason="需要本地模型服务")
def test_live_embedding_benchmark(studio, monkeypatch):
    monkeypatch.setenv("STUDIO_EMBEDDING_BASE_URL", os.environ["STUDIO_LIVE_EMBEDDING_URL"])
    monkeypatch.setenv("STUDIO_EMBEDDING_MODEL", "Qwen/Qwen3-Embedding-0.6B")
    monkeypatch.setenv("STUDIO_EMBEDDING_REVISION", "sha256-0437e45c94563b09")
    client, work = studio
    ids = []
    for title, body in SAMPLES:
        response = client.post(
            work + "/chapters",
            json={
                "title": title,
                "content": {
                    "type": "doc",
                    "content": [{"type": "paragraph", "content": [{"type": "text", "text": body}]}],
                },
            },
        )
        assert response.is_success
        ids.append(response.json()["id"])
    work_id = int(work.split("/")[-1])
    started = perf_counter()
    index = semantic.start(work_id)
    while index["status"] == "building":
        index = semantic.step(work_id, index["id"])
    indexing_ms = round((perf_counter() - started) * 1000)
    assert index["dimension"] == 1024 and index["indexed"] == index["total"]
    rows = []
    for query, expected in QUERIES:
        started = perf_counter()
        with SessionLocal.begin() as db:
            chunks = db.scalars(
                select(Chunk).where(Chunk.work_id == work_id, Chunk.kind == "paragraph")
            ).all()
            terms = set(retrieval.tokens(query))
            lexical = sorted(
                chunks, key=lambda c: (-len(terms.intersection(retrieval.tokens(c.excerpt))), c.id)
            )
            local = retrieval.search(db, work_id, query, limit=100)
        local_ms = round((perf_counter() - started) * 1000)
        started = perf_counter()
        vector = semantic.query_vector(work_id, query)
        with SessionLocal.begin() as db:
            scores = semantic.scores(db, work_id, vector)
            chunks = db.scalars(
                select(Chunk).where(Chunk.work_id == work_id, Chunk.kind == "paragraph")
            ).all()
            ranked = sorted(chunks, key=lambda c: (scores[c.id], c.id))
            hybrid = retrieval.search(db, work_id, query, limit=100, semantic=vector)
        semantic_ms = round((perf_counter() - started) * 1000)
        orders = {
            "keyword": [c.ref for c in lexical],
            "local": list(dict.fromkeys(s["id"] for s in local if s["kind"] == "paragraph")),
            "semantic": [c.ref for c in ranked],
            "hybrid": list(dict.fromkeys(s["id"] for s in hybrid if s["kind"] == "paragraph")),
        }
        rows.append(
            {
                "query": query,
                "expected": SAMPLES[expected][0],
                "top3": {
                    key: [SAMPLES[ids.index(i)][0] for i in order[:3]]
                    for key, order in orders.items()
                },
                "rank": {
                    key: order.index(ids[expected]) + 1 if ids[expected] in order else None
                    for key, order in orders.items()
                },
                "local_ms": local_ms,
                "semantic_ms": semantic_ms,
            }
        )
    report = {
        "index": index,
        "indexing_ms": indexing_ms,
        "test_process_max_rss_kib": resource.getrusage(resource.RUSAGE_SELF).ru_maxrss,
        "hits_at_1": {k: sum(r["rank"][k] == 1 for r in rows) for k in orders},
        "hits_at_3": {
            k: sum(r["rank"][k] is not None and r["rank"][k] <= 3 for r in rows) for k in orders
        },
        "queries": rows,
    }
    print(json.dumps(report, ensure_ascii=False, indent=2))
    if output := os.getenv("STUDIO_BENCHMARK_REPORT"):
        with open(output, "w", encoding="utf-8") as f:
            json.dump(report, f, ensure_ascii=False, indent=2)

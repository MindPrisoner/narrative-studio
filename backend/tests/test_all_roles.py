import json

import pytest
from test_ai import run
from test_studio import chapter

from app.ai import provider


@pytest.mark.parametrize(
    ("role", "external", "expected"),
    [
        ("writer", True, "pending"),
        ("review", True, "pending"),
        ("world", True, "pending"),
        ("character", True, "completed"),
        ("plot", True, "completed"),
        ("consistency", True, "completed"),
        ("coordinator", True, "completed"),
        ("screenplay", True, "pending"),
        ("memory", False, "pending"),
        ("storyboard", False, "pending"),
        ("consistency", False, "completed"),
    ],
)
def test_role_workflows(studio, monkeypatch, role, external, expected):
    client, work = studio
    _, item = chapter(client, work, "阿苇敲响铜钟。")
    monkeypatch.setenv("STUDIO_LLM_MODEL", "test")
    monkeypatch.setenv("STUDIO_LLM_BASE_URL", "http://127.0.0.1:9999/v1")
    calls = []

    def model(messages):
        calls.append(messages)
        if "JSON" in messages[-1]["content"]:
            return iter(
                [
                    json.dumps(
                        {
                            "findings": [
                                {"kind": "suggestion", "text": "考虑让钟声引来访客", "evidence": []}
                            ]
                        },
                        ensure_ascii=False,
                    )
                ]
            )
        return iter(["阿苇听见钟声。"])

    monkeypatch.setattr(provider, "chat", model)
    _, result = run(
        client,
        work,
        role,
        "为铜钟故事提出建议",
        chapter_id=item["id"],
        external=external,
    )
    assert result["status"] == expected, result.get("error")
    assert len(calls) == (3 if role == "coordinator" else 1) if external else not calls


def test_plot_without_sources(studio, monkeypatch):
    client, work = studio
    monkeypatch.setenv("STUDIO_LLM_MODEL", "test")
    monkeypatch.setenv("STUDIO_LLM_BASE_URL", "http://127.0.0.1:9999/v1")

    def model(messages):
        assert "当前没有检索来源" in messages[-1]["content"]
        return iter(['{"findings":[{"kind":"suggestion","text":"从钟声开始","evidence":[]}]}'])

    monkeypatch.setattr(provider, "chat", model)
    _, result = run(client, work, "plot", "xyzzy123", external=True)
    assert result["status"] == "completed"
    assert result["sources"] == []
    assert result["execution"]["analysis"]["findings"][0]["evidence"] == []

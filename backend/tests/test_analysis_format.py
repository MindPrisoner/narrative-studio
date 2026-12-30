import json

import pytest

from app.ai.analysis import AnalysisError, parse

VALID = {"findings": [{"kind": "fact", "text": "守站人敲钟", "evidence": [1]}]}


@pytest.mark.parametrize(
    "wrapper",
    [
        lambda value: value,
        lambda value: "\ufeff  " + value + "\n",
        lambda value: "```json\n" + value + "\n```",
        lambda value: "  ```\r\n" + value + "\r\n```  ",
    ],
)
def test_analysis_accepts_complete_json(wrapper):
    assert parse(wrapper(json.dumps(VALID, ensure_ascii=False)), 1) == VALID


@pytest.mark.parametrize(
    "raw",
    [
        '{"findings":',
        "分析结果如下：" + json.dumps(VALID),
        "```json\n" + json.dumps(VALID) + "\n",
        '{"findings":[],"findings":[]}',
        '{"findings":[{"kind":"fact","text":"事实","evidence":[true]}]}',
        '{"findings":[{"kind":"fact","text":"事实","evidence":["1"]}]}',
        '{"findings":[{"kind":"fact","text":"事实","evidence":[]}]}',
        '{"findings":[{"kind":"fact","text":"事实","evidence":[2]}]}',
        '{"findings":[{"kind":"fact","text":"事实","evidence":[1],"action":"approve"}]}',
    ],
)
def test_analysis_rejects_invalid_or_untrusted_output(raw):
    with pytest.raises(AnalysisError):
        parse(raw, 1)

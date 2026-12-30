"""Local protocol substitute for browser tests. Never enable in production."""

import json

from fastapi import FastAPI
from fastapi.responses import StreamingResponse

app = FastAPI()


@app.post("/v1/chat/completions")
def chat(payload: dict):
    system = payload["messages"][-1]["content"]
    text = (
        "## 创作建议\n\n**潮声**\n\n![图片](https://example.invalid/tracker)\n\n<script>alert(1)</script>"
        if "MARKDOWN_TEST" in json.dumps(payload, ensure_ascii=False)
        else json.dumps(
            {"findings": [{"kind": "fact", "text": "钥匙出现在沙滩", "evidence": [1]}]},
            ensure_ascii=False,
        )
        if "只输出 JSON" in system
        else "黄昏"
    )

    def events():
        yield (
            "data: "
            + json.dumps({"choices": [{"delta": {"content": text}}]}, ensure_ascii=False)
            + "\n\n"
        )
        yield 'data: {"choices":[],"usage":{"total_tokens":12}}\n\n'
        yield "data: [DONE]\n\n"

    return StreamingResponse(events(), media_type="text/event-stream")

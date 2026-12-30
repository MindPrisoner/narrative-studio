"""Optional Qwen3 embedding service. Load only local model files."""

import argparse
import threading

from fastapi import FastAPI, HTTPException
from pydantic import BaseModel, Field


class EmbeddingRequest(BaseModel):
    model: str
    input: list[str] = Field(min_length=1, max_length=16)


def create_app(model_path: str, model_id: str, device: str) -> FastAPI:
    import torch
    from torch.nn import functional
    from transformers import AutoModel, AutoTokenizer

    tokenizer = AutoTokenizer.from_pretrained(
        model_path, padding_side="left", local_files_only=True
    )
    model = (
        AutoModel.from_pretrained(
            model_path, local_files_only=True, use_safetensors=True
        )
        .to(device)
        .eval()
    )
    lock = threading.Lock()
    app = FastAPI(docs_url=None, redoc_url=None, openapi_url=None)

    @app.get("/health")
    def health():
        return {"status": "ok", "model": model_id, "device": device}

    @app.post("/v1/embeddings")
    def embeddings(request: EmbeddingRequest):
        if request.model != model_id or any(
            not text or len(text) > 8000 for text in request.input
        ):
            raise HTTPException(422, "模型或文本长度无效")
        if not lock.acquire(blocking=False):
            raise HTTPException(429, "模型正在处理其他请求")
        try:
            batch = tokenizer(
                request.input,
                padding=True,
                truncation=True,
                max_length=1024,
                return_tensors="pt",
            ).to(device)
            with torch.inference_mode():
                hidden = model(**batch).last_hidden_state[:, -1]
                vectors = (
                    functional.normalize(hidden.float(), p=2, dim=1).cpu().tolist()
                )
            return {
                "object": "list",
                "model": model_id,
                "data": [
                    {"object": "embedding", "index": i, "embedding": v}
                    for i, v in enumerate(vectors)
                ],
            }
        finally:
            lock.release()

    return app


if __name__ == "__main__":
    import uvicorn

    parser = argparse.ArgumentParser()
    parser.add_argument("--model-path", required=True)
    parser.add_argument("--model-id", default="Qwen/Qwen3-Embedding-0.6B")
    parser.add_argument("--device", choices=["cpu", "cuda"], default="cpu")
    parser.add_argument("--port", type=int, default=28115)
    parser.add_argument("--host", choices=["127.0.0.1", "0.0.0.0"], default="127.0.0.1")
    args = parser.parse_args()
    uvicorn.run(
        create_app(args.model_path, args.model_id, args.device),
        host=args.host,
        port=args.port,
        access_log=False,
    )

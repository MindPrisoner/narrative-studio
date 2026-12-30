"""Opt-in model boundary. Requests use a server-configured URL, never user input."""

import ipaddress
import json
import os
from contextvars import ContextVar
from math import isfinite
from urllib.parse import urlsplit

import httpx

from app import model_settings

usage_sink: ContextVar[dict | None] = ContextVar("usage_sink", default=None)


def output_limit() -> int:
    """Maximum requested completion tokens per model call."""
    try:
        value = int(model_settings.current()["STUDIO_LLM_MAX_TOKENS"])
    except ValueError:
        value = 8192
    return min(16384, max(128, value))


class StreamError(ValueError):
    """A safe, user-visible model protocol failure."""


def endpoint(value: str, *, internal_embedding: bool = False) -> str | None:
    base = value.rstrip("/")
    try:
        url = urlsplit(base)
        _ = url.port
    except ValueError:
        return None
    if (
        not url.hostname
        or url.username
        or url.password
        or url.query
        or url.fragment
        or any(char.isspace() for char in base)
    ):
        return None
    try:
        local = ipaddress.ip_address(url.hostname).is_loopback
    except ValueError:
        local = url.hostname == "localhost"
    internal = (
        internal_embedding
        and os.getenv("STUDIO_EMBEDDING_INTERNAL_HTTP") == "1"
        and url.hostname == "embedding"
        and url.port == 8080
        and url.path == "/v1"
    )
    return base if url.scheme == "https" or (url.scheme == "http" and (local or internal)) else None


def embedding_config() -> dict:
    values = model_settings.current()
    base = endpoint(values["STUDIO_EMBEDDING_BASE_URL"], internal_embedding=True)
    model = values["STUDIO_EMBEDDING_MODEL"]
    revision = values["STUDIO_EMBEDDING_REVISION"]
    return (
        {"endpoint": base, "model": model, "revision": revision}
        if base and model and revision
        else {}
    )


def config() -> dict:
    values = model_settings.current()
    base = endpoint(values["STUDIO_LLM_BASE_URL"])
    model = values["STUDIO_LLM_MODEL"]
    embedding = embedding_config()
    return {
        "model": model if base and model else None,
        "endpoint": base if base and model else None,
        "embedding": bool(embedding),
        "embedding_config": embedding,
        "max_output_tokens": output_limit(),
    }


def client(key_variable: str = "STUDIO_LLM_API_KEY") -> httpx.Client:
    key = model_settings.current().get(key_variable)
    headers = {"Authorization": f"Bearer {key}"} if key else {}
    return httpx.Client(headers=headers, timeout=httpx.Timeout(60.0, connect=8.0), trust_env=False)


def destination(settings: dict) -> str:
    embedding = embedding_config()
    suffix = (
        f"{embedding['endpoint']} · {embedding['model']} · {embedding['revision']}"
        if embedding
        else ""
    )
    return f"{settings['endpoint']} · {settings['model']} · {suffix}"


def embed(texts: list[str]) -> list[list[float]]:
    settings = embedding_config()
    if not settings:
        raise ValueError("Embedding 未配置")
    with client("STUDIO_EMBEDDING_API_KEY") as http:
        response = http.post(
            settings["endpoint"] + "/embeddings",
            json={"model": settings["model"], "input": texts},
        )
        response.raise_for_status()
        items = sorted(response.json()["data"], key=lambda item: item["index"])
        if [item["index"] for item in items] != list(range(len(texts))):
            raise ValueError("向量数不匹配")
        vectors = [item["embedding"] for item in items]
        for vector in vectors:
            if (
                not isinstance(vector, list)
                or not 1 <= len(vector) <= 16000
                or len(vector) != len(vectors[0])
                or not all(type(x) in (float, int) and isfinite(x) for x in vector)
                or not any(vector)
            ):
                raise ValueError("向量格式无效")
        return vectors


def chat(messages: list[dict]):
    settings = config()
    payload = {
        "model": settings["model"],
        "messages": messages,
        "stream": True,
        "max_tokens": output_limit(),
    }
    if model_settings.current()["STUDIO_LLM_STREAM_USAGE"] == "1":
        payload["stream_options"] = {"include_usage": True}
    with (
        client() as http,
        http.stream(
            "POST",
            settings["endpoint"] + "/chat/completions",
            json=payload,
        ) as response,
    ):
        response.raise_for_status()
        finished = False
        for line in response.iter_lines():
            if not line.startswith("data:"):
                continue
            data = line[5:].strip()
            if data == "[DONE]":
                return
            try:
                packet = json.loads(data)
            except json.JSONDecodeError:
                raise StreamError("模型流返回了无效数据，请检查服务兼容性。") from None
            if not isinstance(packet, dict):
                raise StreamError("模型流返回格式无效。")
            if packet.get("error"):
                raise StreamError("模型服务返回错误，请检查服务状态。")
            sink = usage_sink.get()
            if sink is not None and isinstance(packet.get("usage"), dict):
                sink.update(
                    {
                        k: v
                        for k, v in packet["usage"].items()
                        if k in {"prompt_tokens", "completion_tokens", "total_tokens"}
                        and type(v) is int
                        and v >= 0
                    }
                )
            choices = packet.get("choices", [])
            if choices:
                reason = choices[0].get("finish_reason")
                if reason == "content_filter":
                    raise StreamError("模型服务过滤了本次输出，请调整请求。")
                delta = choices[0].get("delta") or {}
                text = delta.get("content")
                if text:
                    yield text
                if reason == "length":
                    raise StreamError(
                        f"模型输出达到长度上限（{output_limit()} Token）。"
                        "请缩小任务范围或由管理员调整输出上限。"
                    )
                if reason == "stop":
                    finished = True
        if finished:
            return
        raise StreamError("模型连接提前结束，未收到完整结果，请稍后重试。")

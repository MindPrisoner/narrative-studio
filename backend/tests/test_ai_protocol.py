import json

import httpx
import pytest

from app.ai import provider


def install_transport(monkeypatch, handler):
    monkeypatch.setenv("STUDIO_LLM_BASE_URL", "https://example.invalid/v1")
    monkeypatch.setenv("STUDIO_LLM_MODEL", "test-model")
    monkeypatch.setattr(
        provider, "client", lambda *args: httpx.Client(transport=httpx.MockTransport(handler))
    )


def test_stream_usage_and_payload(monkeypatch):
    def handle(request):
        payload = json.loads(request.content)
        assert request.url.path == "/v1/chat/completions"
        assert payload["max_tokens"] == provider.output_limit()
        body = (
            'data: {"choices":[{"delta":{"content":"雾"},"finish_reason":null}]}\n\n'
            'data: {"choices":[],"usage":{"total_tokens":7}}\n\n'
            "data: [DONE]\n\n"
        )
        return httpx.Response(200, text=body)

    install_transport(monkeypatch, handle)
    usage = {}
    token = provider.usage_sink.set(usage)
    try:
        assert list(provider.chat([{"role": "user", "content": "原创样本"}])) == ["雾"]
    finally:
        provider.usage_sink.reset(token)
    assert usage == {"total_tokens": 7}


@pytest.mark.parametrize(
    "body",
    [
        'data: {"choices":[{"delta":{"content":"雾"}}]}\n\n',
        'data: {"choices":[{"delta":{},"finish_reason":"length"}]}\n\n',
        'data: {"error":{"message":"private error"}}\n\n',
    ],
)
def test_broken_stream_rejected(monkeypatch, body):
    install_transport(monkeypatch, lambda _: httpx.Response(200, text=body))
    with pytest.raises(ValueError):
        list(provider.chat([{"role": "user", "content": "原创样本"}]))


@pytest.mark.parametrize(
    ("body", "message"),
    [
        ('data: {"choices":[{"delta":{},"finish_reason":"length"}]}\n\n', "长度上限"),
        ('data: {"choices":[{"delta":{},"finish_reason":"content_filter"}]}\n\n', "过滤"),
        ("data: {broken\n\n", "无效数据"),
        ('data: {"error":{"message":"private"}}\n\n', "服务返回错误"),
        ('data: {"choices":[{"delta":{"content":"雾"}}]}\n\n', "提前结束"),
    ],
)
def test_stream_failure_is_safe_and_actionable(monkeypatch, body, message):
    install_transport(monkeypatch, lambda _: httpx.Response(200, text=body))
    with pytest.raises(provider.StreamError, match=message) as error:
        list(provider.chat([{"role": "user", "content": "原创样本"}]))
    assert "private" not in str(error.value)


def test_stop_without_done_preserves_usage(monkeypatch):
    body = (
        'data: {"choices":[{"delta":{"content":"雾"},"finish_reason":"stop"}]}\n\n'
        'data: {"choices":[],"usage":{"total_tokens":7}}\n\n'
    )
    install_transport(monkeypatch, lambda _: httpx.Response(200, text=body))
    usage = {}
    token = provider.usage_sink.set(usage)
    try:
        assert list(provider.chat([{"role": "user", "content": "原创样本"}])) == ["雾"]
    finally:
        provider.usage_sink.reset(token)
    assert usage == {"total_tokens": 7}


@pytest.mark.parametrize(
    ("value", "expected"),
    [("128", 128), ("8192", 8192), ("16384", 16384), ("99999", 16384), ("bad", 8192)],
)
def test_output_limit(monkeypatch, value, expected):
    monkeypatch.setenv("STUDIO_LLM_MAX_TOKENS", value)
    assert provider.output_limit() == expected


def test_length_preserves_final_delta(monkeypatch):
    body = 'data: {"choices":[{"delta":{"content":"末句"},"finish_reason":"length"}]}\n\n'
    install_transport(monkeypatch, lambda _: httpx.Response(200, text=body))
    stream = provider.chat([{"role": "user", "content": "原创样本"}])
    assert next(stream) == "末句"
    with pytest.raises(provider.StreamError, match="长度上限"):
        next(stream)


def test_embedding_independent_and_validated(monkeypatch):
    monkeypatch.delenv("STUDIO_LLM_MODEL", raising=False)
    monkeypatch.setenv("STUDIO_EMBEDDING_BASE_URL", "https://vectors.invalid/v1")
    monkeypatch.setenv("STUDIO_EMBEDDING_MODEL", "vectors")
    monkeypatch.setenv("STUDIO_EMBEDDING_REVISION", "v1")

    def handle(request):
        assert request.url.host == "vectors.invalid"
        return httpx.Response(200, json={"data": [{"index": 0, "embedding": [0, 0]}]})

    monkeypatch.setattr(
        provider, "client", lambda *args: httpx.Client(transport=httpx.MockTransport(handle))
    )
    assert provider.config()["embedding"]
    with pytest.raises(ValueError):
        provider.embed(["原创样本"])


def test_internal_embedding_is_explicit_and_limited(monkeypatch):
    monkeypatch.delenv("STUDIO_EMBEDDING_INTERNAL_HTTP", raising=False)
    assert provider.endpoint("http://embedding:8080/v1", internal_embedding=True) is None
    monkeypatch.setenv("STUDIO_EMBEDDING_INTERNAL_HTTP", "1")
    assert provider.endpoint("http://embedding:8080/v1", internal_embedding=True)
    assert provider.endpoint("http://embedding:8080/v1") is None
    assert provider.endpoint("http://other:8080/v1", internal_embedding=True) is None
    assert provider.endpoint("http://[") is None

import json
from uuid import uuid4

import httpx
import pytest
from sqlalchemy import delete, select

from app import model_settings
from app.ai import provider
from app.db import SessionLocal
from app.models import User


def test_admin_setup_and_encrypted_settings(client, author, monkeypatch):
    # This test owns only its newly created account and the singleton settings row.
    with SessionLocal() as db:
        if db.get(model_settings.ModelSettings, 1) or db.scalar(
            select(User.id).where(User.is_admin.is_(True)).limit(1)
        ):
            pytest.skip("需要没有管理员和模型配置的独立测试库")

    for key, value in model_settings.DEFAULTS.items():
        monkeypatch.setenv(key, value)
    monkeypatch.setenv("STUDIO_SETTINGS_KEY", "a" * 64)
    monkeypatch.setenv("STUDIO_SETUP_TOKEN", "b" * 64)
    username = f"admin-{uuid4().hex}"
    password = "test-password-123"
    try:
        ordinary = author()
        assert ordinary.get("/api/admin/model-settings").status_code == 403
        assert client.get("/api/admin/model-settings").status_code == 401
        assert client.get("/api/setup/status").json()["available"]
        credentials = {"username": username, "password": password, "token": "c" * 64}
        assert client.post("/api/setup/admin", json=credentials).status_code == 403
        credentials["token"] = "b" * 64
        result = client.post("/api/setup/admin", json=credentials)
        assert result.status_code == 200 and result.json()["is_admin"]
        assert not client.get("/api/setup/status").json()["available"]
        assert client.post("/api/setup/admin", json=credentials).status_code == 409

        route = "/api/admin/model-settings"
        initial = client.get(route).json()
        assert initial["writable"] and initial["version"] == 0
        settings = {
            "version": 0,
            "chat": {
                "url": "https://model.example/v1",
                "model": "test-model",
                "key": "secret-test-key",
            },
            "embedding": {"url": "", "model": "", "revision": ""},
        }
        assert client.put(route, json=settings).json()["version"] == 1
        response = client.get(route)
        assert response.json()["chat"]["has_key"]
        assert "secret-test-key" not in response.text
        with SessionLocal() as db:
            ciphertext = db.get(model_settings.ModelSettings, 1).ciphertext
            assert b"secret-test-key" not in ciphertext
            assert "secret-test-key" in model_settings.read(db)[0]["STUDIO_LLM_API_KEY"]

        assert client.put(route, json=settings).status_code == 409
        settings["version"] = 1
        settings["chat"]["key"] = ""
        settings["chat"]["url"] = "https://other.example/v1"
        assert client.put(route, json=settings).status_code == 422
        settings["chat"]["url"] = "http://other.example/v1"
        settings["chat"]["key"] = "replacement-key"
        assert client.put(route, json=settings).status_code == 422
        settings["chat"]["url"] = "https://model.example/v1"
        settings["chat"]["key"] = ""

        calls = []

        def mock_client(key_variable="STUDIO_LLM_API_KEY"):
            def respond(request):
                calls.append((request.url.path, json.loads(request.content)))
                assert model_settings.current()[key_variable] == "secret-test-key"
                return httpx.Response(
                    200, text='data: {"choices":[{"delta":{"content":"OK"}}]}\n\n'
                )

            return httpx.Client(transport=httpx.MockTransport(respond))

        monkeypatch.setattr(provider, "client", mock_client)
        result = client.post(
            route + "/test",
            json={
                "kind": "chat",
                "settings": settings,
                "confirm_external": True,
            },
        )
        assert result.status_code == 200, result.text
        assert calls[0][0] == "/v1/chat/completions"
        assert calls[0][1]["max_tokens"] == 1

        settings["chat"].update(url="", model="", clear_key=True)
        assert client.put(route, json=settings).json()["version"] == 2
        assert not client.get(route).json()["chat"]["has_key"]
    finally:
        with SessionLocal.begin() as db:
            db.execute(
                delete(model_settings.ModelSettings).where(model_settings.ModelSettings.id == 1)
            )
            db.execute(delete(User).where(User.username == username))

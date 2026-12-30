import os
from uuid import uuid4

import pytest
from fastapi.testclient import TestClient
from sqlalchemy import delete
from sqlalchemy.engine import make_url

database = os.environ.get("STUDIO_TEST_DATABASE_URL")
if not database or not make_url(database).database.endswith("_test"):
    raise pytest.UsageError("STUDIO_TEST_DATABASE_URL 必须指向独立的 *_test 数据库")

os.environ["STUDIO_DATABASE_URL"] = database
os.environ["STUDIO_SECURE_COOKIE"] = "1"
for variable in (
    "STUDIO_LLM_BASE_URL",
    "STUDIO_LLM_API_KEY",
    "STUDIO_LLM_MODEL",
    "STUDIO_EMBEDDING_MODEL",
):
    os.environ.pop(variable, None)

from app.db import SessionLocal
from app.main import app
from app.models import User


@pytest.fixture
def client():
    with TestClient(app, base_url="https://testserver", headers={"X-Studio": "1"}) as browser:
        yield browser


@pytest.fixture
def author():
    names = []

    def register():
        browser = TestClient(app, base_url="https://testserver", headers={"X-Studio": "1"})
        name = f"test-{uuid4().hex}"
        response = browser.post(
            "/api/auth/register", json={"username": name, "password": uuid4().hex}
        )
        assert response.status_code in (200, 201), response.text
        names.append(name)
        return browser

    yield register
    with SessionLocal.begin() as session:
        session.execute(delete(User).where(User.username.in_(names)))


@pytest.fixture
def studio(author):
    browser = author()
    result = browser.post("/api/works", json={"title": "雾港来信", "outline": "渡船失踪"})
    assert result.status_code in (200, 201), result.text
    return browser, "/api/works/" + str(result.json()["id"])

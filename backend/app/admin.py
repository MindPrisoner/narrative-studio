"""Instance setup and administrator-only model configuration."""

import json
import os
import re
import secrets
from typing import Annotated, Literal

import httpx
from argon2.exceptions import InvalidHashError, VerificationError
from fastapi import APIRouter, Cookie, Depends, HTTPException, Response
from pydantic import BaseModel, ConfigDict, Field
from sqlalchemy import select, text
from sqlalchemy.exc import IntegrityError, SQLAlchemyError

from . import auth, model_settings
from .ai import provider
from .auth import DB, Credentials, current_user
from .models import User

router = APIRouter(tags=["工作室设置"])
CurrentAdmin = Annotated[User, Depends(current_user, scope="function")]


def require_admin(user: CurrentAdmin) -> User:
    if not user.is_admin:
        raise HTTPException(403, "仅管理员可以修改工作室配置")
    return user


Admin = Annotated[User, Depends(require_admin, scope="function")]


def setup_token() -> str | None:
    value = os.getenv("STUDIO_SETUP_TOKEN", "").strip()
    return value if re.fullmatch(r"[0-9a-fA-F]{64}", value) else None


@router.get("/setup/status")
def setup_status(db: DB):
    exists = db.scalar(select(User.id).where(User.is_admin.is_(True)).limit(1)) is not None
    return {"available": bool(setup_token() and not exists)}


class Setup(Credentials):
    model_config = ConfigDict(extra="forbid")
    token: str = Field(pattern=r"^[0-9a-fA-F]{64}$", repr=False)


@router.post("/setup/admin")
def setup_admin(
    payload: Setup, response: Response, db: DB, previous: str = Cookie("", alias=auth.cookie_name)
):
    token = setup_token()
    if not token or not secrets.compare_digest(token, payload.token):
        raise HTTPException(403, "初始化令牌无效或未启用")
    db.execute(text("SELECT pg_advisory_xact_lock(72819343)"))
    if db.scalar(select(User.id).where(User.is_admin.is_(True)).limit(1)) is not None:
        raise HTTPException(409, "管理员已设置")
    user = db.scalar(select(User).where(User.username == payload.username).with_for_update())
    if user:
        try:
            auth.hasher.verify(user.password_hash, payload.password)
        except (VerificationError, InvalidHashError):
            raise HTTPException(403, "账户凭据不正确") from None
    else:
        user = User(username=payload.username, password_hash=auth.hasher.hash(payload.password))
        db.add(user)
    user.is_admin = True
    try:
        db.flush()
    except IntegrityError:
        raise HTTPException(409, "用户名已存在，请重新尝试") from None
    auth.start_session(db, user, response, previous)
    return {"id": user.id, "username": user.username, "is_admin": True}


class ServiceInput(BaseModel):
    model_config = ConfigDict(extra="forbid", str_strip_whitespace=True)
    url: str = Field(default="", max_length=1000)
    model: str = Field(default="", max_length=200, pattern=r"^[^\x00\r\n]*$")
    key: str = Field(default="", max_length=4096, pattern=r"^[^\x00\r\n]*$", repr=False)
    clear_key: bool = False


class ChatInput(ServiceInput):
    max_tokens: int = Field(default=8192, ge=128, le=16384)
    stream_usage: bool = True


class EmbeddingInput(ServiceInput):
    revision: str = Field(default="", max_length=200, pattern=r"^[^\x00\r\n]*$")


class SettingsInput(BaseModel):
    model_config = ConfigDict(extra="forbid")
    version: int = Field(ge=0)
    chat: ChatInput
    embedding: EmbeddingInput


def merge_service(values: dict, section: ServiceInput, prefix: str, *, embedding: bool):
    url_key, model_key, secret_key = (
        f"STUDIO_{prefix}_BASE_URL",
        f"STUDIO_{prefix}_MODEL",
        f"STUDIO_{prefix}_API_KEY",
    )
    url = section.url.rstrip("/")
    if bool(url) != bool(section.model):
        raise HTTPException(422, "服务地址和模型名称需要同时填写")
    if url and provider.endpoint(url, internal_embedding=embedding) is None:
        raise HTTPException(422, "服务地址须使用 HTTPS，或允许的本地地址")
    if section.key and section.clear_key:
        raise HTTPException(422, "不能同时替换和删除密钥")
    old_key = values[secret_key]
    if old_key and url != values[url_key].rstrip("/") and not (section.key or section.clear_key):
        raise HTTPException(422, "更改服务地址时请重新填写或明确删除原密钥")
    key = section.key or ("" if section.clear_key else old_key)
    if key and not url:
        raise HTTPException(422, "关闭服务前请明确删除其密钥")
    values[url_key], values[model_key], values[secret_key] = url, section.model, key


def merge(values: dict, payload: SettingsInput) -> dict:
    result = values.copy()
    merge_service(result, payload.chat, "LLM", embedding=False)
    merge_service(result, payload.embedding, "EMBEDDING", embedding=True)
    if bool(payload.embedding.url) != bool(payload.embedding.revision):
        raise HTTPException(422, "向量服务需要固定的模型版本标识")
    result["STUDIO_EMBEDDING_REVISION"] = payload.embedding.revision
    result["STUDIO_LLM_MAX_TOKENS"] = str(payload.chat.max_tokens)
    result["STUDIO_LLM_STREAM_USAGE"] = "1" if payload.chat.stream_usage else "0"
    return result


def state(db) -> tuple[dict, int]:
    try:
        return model_settings.read(db)
    except (model_settings.SettingsUnavailable, SQLAlchemyError):
        raise HTTPException(503, "模型配置不可用，请核对部署密钥并重新加载") from None


@router.get("/admin/model-settings")
def get_settings(_user: Admin, db: DB):
    values, version = state(db)
    with model_settings.use(values):
        limit = provider.output_limit()
    return {
        "version": version,
        "writable": bool(model_settings.master_key()),
        "source": "database" if version else "environment",
        "chat": {
            "url": values["STUDIO_LLM_BASE_URL"],
            "model": values["STUDIO_LLM_MODEL"],
            "has_key": bool(values["STUDIO_LLM_API_KEY"]),
            "max_tokens": limit,
            "stream_usage": values["STUDIO_LLM_STREAM_USAGE"] == "1",
        },
        "embedding": {
            "url": values["STUDIO_EMBEDDING_BASE_URL"],
            "model": values["STUDIO_EMBEDDING_MODEL"],
            "revision": values["STUDIO_EMBEDDING_REVISION"],
            "has_key": bool(values["STUDIO_EMBEDDING_API_KEY"]),
        },
    }


@router.put("/admin/model-settings")
def update_settings(payload: SettingsInput, _user: Admin, db: DB):
    values, _ = state(db)
    values = merge(values, payload)
    try:
        version = model_settings.save(db, values, payload.version)
    except model_settings.SettingsUnavailable as exc:
        raise HTTPException(409 if "重新加载" in str(exc) else 503, str(exc)) from None
    return {"version": version}


class Probe(BaseModel):
    model_config = ConfigDict(extra="forbid")
    kind: Literal["chat", "embedding"]
    settings: SettingsInput
    confirm_external: Literal[True]


def probe_chat(values: dict):
    url = provider.endpoint(values["STUDIO_LLM_BASE_URL"])
    if not url or not values["STUDIO_LLM_MODEL"]:
        raise HTTPException(422, "请先填写聊天服务地址和模型名称")
    body = {
        "model": values["STUDIO_LLM_MODEL"],
        "messages": [{"role": "user", "content": "连接测试，请回复 OK"}],
        "stream": True,
        "max_tokens": 1,
    }
    if values["STUDIO_LLM_STREAM_USAGE"] == "1":
        body["stream_options"] = {"include_usage": True}
    with (
        provider.client() as client,
        client.stream("POST", url + "/chat/completions", json=body) as response,
    ):
        response.raise_for_status()
        for index, line in enumerate(response.iter_lines()):
            if index > 100 or len(line) > 65536:
                break
            if not line.startswith("data:"):
                continue
            data = line[5:].strip()
            if data == "[DONE]":
                break
            packet = json.loads(data)
            if (
                isinstance(packet, dict)
                and isinstance(packet.get("choices"), list)
                and packet["choices"]
                and isinstance(packet["choices"][0], dict)
                and "delta" in packet["choices"][0]
            ):
                return
    raise ValueError("invalid stream")


@router.post("/admin/model-settings/test")
def test_settings(payload: Probe, _user: Admin, db: DB):
    values, version = state(db)
    if version != payload.settings.version:
        raise HTTPException(409, "配置已变化，请重新加载")
    values = merge(values, payload.settings)
    try:
        with model_settings.use(values):
            if payload.kind == "chat":
                probe_chat(values)
            else:
                provider.embed(["连接测试"])
    except httpx.HTTPStatusError as exc:
        raise HTTPException(
            422, f"服务返回 HTTP {exc.response.status_code}，请检查地址、密钥和模型"
        ) from None
    except (httpx.HTTPError, ValueError, KeyError, TypeError):
        raise HTTPException(422, "连接失败或接口格式不兼容，请检查网络和服务配置") from None
    return {"ok": True}

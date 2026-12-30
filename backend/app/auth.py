import hashlib
import os
import secrets
from datetime import timedelta
from typing import Annotated

from argon2 import PasswordHasher
from argon2.exceptions import VerifyMismatchError
from fastapi import APIRouter, Cookie, Depends, HTTPException, Response
from pydantic import BaseModel, StringConstraints
from sqlalchemy import delete, select
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session

from .db import get_db
from .models import LoginSession, User, now

router = APIRouter(prefix="/auth", tags=["身份"])
hasher = PasswordHasher(memory_cost=32768, time_cost=3, parallelism=2)
dummy_hash = hasher.hash(secrets.token_hex(32))
cookie_name = "studio_session"
session_lifetime = timedelta(days=7)
DB = Annotated[Session, Depends(get_db, scope="function")]


class Credentials(BaseModel):
    username: Annotated[
        str,
        StringConstraints(
            strip_whitespace=True, min_length=2, max_length=64, pattern=r"^[^\x00]+$"
        ),
    ]
    password: Annotated[str, StringConstraints(min_length=10, max_length=128)]


class Profile(BaseModel):
    id: int
    username: str


class SessionProfile(Profile):
    is_admin: bool = False


def digest(token: str) -> str:
    return hashlib.sha256(token.encode()).hexdigest()


def current_user(
    db: DB,
    token: str = Cookie("", alias=cookie_name),
) -> User:
    user = db.scalar(
        select(User)
        .join(LoginSession)
        .where(LoginSession.digest == digest(token), LoginSession.expires_at > now())
    )
    if user is None:
        raise HTTPException(401, "请先登录")
    return user


def start_session(db: Session, user: User, response: Response, previous: str) -> User:
    db.execute(
        delete(LoginSession).where(
            (LoginSession.expires_at <= now()) | (LoginSession.digest == digest(previous))
        )
    )
    token = secrets.token_urlsafe(32)
    db.add(LoginSession(digest=digest(token), user_id=user.id, expires_at=now() + session_lifetime))
    response.set_cookie(
        cookie_name,
        token,
        max_age=int(session_lifetime.total_seconds()),
        secure=os.getenv("STUDIO_SECURE_COOKIE", "1") != "0",
        httponly=True,
        samesite="strict",
    )
    return user


@router.post("/register", response_model=SessionProfile, response_model_exclude_defaults=True)
def register(
    payload: Credentials,
    response: Response,
    db: DB,
    previous: str = Cookie("", alias=cookie_name),
):
    user = User(username=payload.username, password_hash=hasher.hash(payload.password))
    db.add(user)
    try:
        db.flush()
    except IntegrityError as exc:
        raise HTTPException(409, "用户名已存在") from exc
    return start_session(db, user, response, previous)


@router.post("/login", response_model=SessionProfile, response_model_exclude_defaults=True)
def login(
    payload: Credentials,
    response: Response,
    db: DB,
    previous: str = Cookie("", alias=cookie_name),
):
    user = db.scalar(select(User).where(User.username == payload.username))
    try:
        hasher.verify(user.password_hash if user else dummy_hash, payload.password)
    except VerifyMismatchError as exc:
        raise HTTPException(401, "用户名或密码错误") from exc
    if user is None:
        raise HTTPException(401, "用户名或密码错误")
    return start_session(db, user, response, previous)


@router.get("/me", response_model=SessionProfile, response_model_exclude_defaults=True)
def me(user: Annotated[User, Depends(current_user)]):
    return user


@router.post("/logout", status_code=204)
def logout(
    response: Response,
    db: DB,
    token: str = Cookie("", alias=cookie_name),
):
    db.execute(delete(LoginSession).where(LoginSession.digest == digest(token)))
    response.delete_cookie(cookie_name)

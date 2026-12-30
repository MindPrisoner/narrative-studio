from typing import Annotated

from fastapi import APIRouter, Depends, HTTPException, Path
from pydantic import BaseModel, StringConstraints
from sqlalchemy import ForeignKey, or_, select
from sqlalchemy.orm import Mapped, Session, mapped_column

from .auth import Profile, current_user
from .db import Base, get_db
from .models import User, Work

router = APIRouter(prefix="/works/{work_id}/readers", tags=["只读授权"])
DB = Annotated[Session, Depends(get_db, scope="function")]
Author = Annotated[User, Depends(current_user)]
Id = Annotated[int, Path(ge=1, le=2**31 - 1)]


class Reader(Base):
    __tablename__ = "work_readers"
    work_id: Mapped[int] = mapped_column(
        ForeignKey("works.id", ondelete="CASCADE"), primary_key=True
    )
    user_id: Mapped[int] = mapped_column(
        ForeignKey("users.id", ondelete="CASCADE"), primary_key=True, index=True
    )


class Invite(BaseModel):
    username: Annotated[str, StringConstraints(strip_whitespace=True, min_length=2, max_length=64)]


def readable_works(user_id: int):
    grants = select(Reader.work_id).where(Reader.user_id == user_id)
    return or_(Work.owner_id == user_id, Work.id.in_(grants))


def reader_work(db: Session, user: User, work_id: int) -> Work | None:
    return db.scalar(select(Work).where(Work.id == work_id, readable_works(user.id)))


def require_owner(db: Session, user: User, work_id: int, lock=False):
    statement = select(Work.id).where(Work.id == work_id, Work.owner_id == user.id)
    if db.scalar(statement.with_for_update() if lock else statement) is None:
        raise HTTPException(404, "找不到作品")


@router.get("", response_model=list[Profile])
def readers(work_id: Id, user: Author, db: DB):
    require_owner(db, user, work_id)
    return db.scalars(
        select(User).join(Reader).where(Reader.work_id == work_id).order_by(User.username)
    ).all()


@router.post("", response_model=Profile)
def invite(work_id: Id, user: Author, db: DB, payload: Invite):
    require_owner(db, user, work_id, lock=True)
    reader = db.scalar(select(User).where(User.username == payload.username))
    if reader is None:
        raise HTTPException(404, "找不到此账户")
    if reader.id == user.id:
        raise HTTPException(422, "作者已拥有全部权限")
    if db.get(Reader, (work_id, reader.id)) is None:
        db.add(Reader(work_id=work_id, user_id=reader.id))
    return reader


@router.delete("/{user_id}", status_code=204)
def revoke(work_id: Id, user_id: Id, user: Author, db: DB):
    require_owner(db, user, work_id, lock=True)
    grant = db.get(Reader, (work_id, user_id))
    if grant is None:
        raise HTTPException(404, "找不到授权")
    db.delete(grant)

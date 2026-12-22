"""Administrator review of account applications."""
from typing import Literal

from fastapi import APIRouter, Depends, Query
from pydantic import BaseModel, Field
from sqlalchemy import select
from sqlalchemy.orm import Session

from ...core.exceptions import BizError
from ...core.response import ok
from ...db.base import get_db
from ...models.user import User, utcnow
from ..deps import get_admin_user

router = APIRouter(prefix="/admin", tags=["账号审核"])


class Review(BaseModel):
    decision: Literal["approve", "reject", "suspend"]
    version: int = Field(ge=0)
    note: str = Field(default="", max_length=256)


def account_data(user):
    return {**user.to_dict(), "version": user.session_version, "reviewed_by": user.reviewed_by,
            "reviewed_at": user.reviewed_at.isoformat() if user.reviewed_at else None,
            "review_note": user.review_note}


@router.get("/users")
def users(status: Literal["pending", "approved", "rejected", "disabled"] = "pending",
          keyword: str = "", page: int = Query(1, ge=1), db: Session = Depends(get_db),
          _admin=Depends(get_admin_user)):
    query = db.query(User)
    query = query.filter(User.is_active.is_(False)) if status == "disabled" else query.filter(User.approval_status == status, User.is_active.is_(True))
    if keyword.strip():
        query = query.filter(User.username.contains(keyword.strip(), autoescape=True))
    total = query.count()
    rows = query.order_by(User.created_at, User.id).offset((page - 1) * 20).limit(20).all()
    return ok({"total": total, "items": [account_data(user) for user in rows]})


@router.patch("/users/{user_id}/review")
def review(user_id: int, payload: Review, db: Session = Depends(get_db), admin=Depends(get_admin_user)):
    user = db.scalar(select(User).where(User.id == user_id).with_for_update())
    if not user:
        raise BizError("账号不存在", code=404, http_status=404)
    if user.is_admin:
        raise BizError("管理员账号不通过审核入口变更状态", code=409, http_status=409)
    if user.session_version != payload.version:
        raise BizError("账号状态已变化，请刷新后重试", code=409, http_status=409)
    if payload.decision == "suspend":
        if user.approval_status != "approved" or not user.is_active:
            raise BizError("仅可停用已通过审核的账号", code=409, http_status=409)
        user.is_active = False
    else:
        user.approval_status = "approved" if payload.decision == "approve" else "rejected"
        user.is_active = True
    user.reviewed_by, user.reviewed_at = admin.id, utcnow()
    user.review_note = payload.note.strip()
    user.session_version += 1
    db.commit()
    return ok(account_data(user), message="审核结果已保存")

"""认证接口：注册 / 登录 / 当前用户 / 改密码。

所有接口返回统一包装 {"code", "message", "data"}，
因此路由不声明 response_model，schema 只负责输入校验与 data 构造。
"""
from fastapi import APIRouter, Depends
from pydantic import BaseModel, Field, field_validator
from sqlalchemy.orm import Session

from ...core.exceptions import BizError
from ...core.response import ok
from ...core.security import create_access_token, hash_password, validate_new_password
from ...db.base import get_db
from ...models.user import User
from ...schemas.auth import LoginRequest, RegisterRequest, UserOut
from ...services.user_service import UserService
from ..deps import get_current_user

router = APIRouter(prefix="/auth", tags=["认证"])


class ChangePasswordRequest(BaseModel):
    old_password: str = Field(min_length=1, max_length=64)
    new_password: str = Field(min_length=6, max_length=64)
    _password_rule = field_validator("new_password")(validate_new_password)


def _login_data(user: User) -> dict:
    return {
        "access_token": create_access_token(str(user.id), session_version=user.session_version),
        "token_type": "bearer",
        "user": UserOut.model_validate(user.to_dict()).model_dump(),
    }


@router.post("/register")
def register(req: RegisterRequest, db: Session = Depends(get_db)):
    """提交注册申请，审核通过前不签发登录凭证。"""
    user = UserService.register(db, req)
    return ok({"username": user.username, "approval_status": user.approval_status}, message="申请已提交，请等待管理员审核")


@router.post("/login")
def login(req: LoginRequest, db: Session = Depends(get_db)):
    user = UserService.authenticate(db, req.username, req.password)
    return ok(_login_data(user), message="登录成功")


@router.get("/me")
def me(current_user: User = Depends(get_current_user)):
    return ok(UserOut.model_validate(current_user.to_dict()).model_dump())


@router.put("/password")
def change_password(
    body: ChangePasswordRequest,
    current_user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
):
    db.refresh(current_user, with_for_update=True)
    UserService.check_access(current_user)
    if not UserService.verify_password(db, current_user, body.old_password):
        raise BizError("原密码错误")
    if body.old_password == body.new_password:
        raise BizError("新密码不能与原密码相同")
    current_user.password_hash = hash_password(body.new_password)
    current_user.session_version = User.session_version + 1
    db.commit()
    return ok(None, message="密码已修改")

"""用户领域业务逻辑。

路由层不直接操作 ORM，统一走 service ——
这就是未来拆"用户微服务"时可以整体搬走的边界。
"""
from sqlalchemy import select
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session

from ..core.exceptions import BizError
from ..core.security import hash_password, verify_password, validate_new_password
from ..models.user import User
from ..schemas.auth import RegisterRequest


class UserService:
    @staticmethod
    def get_by_id(db: Session, user_id: int) -> User | None:
        return db.get(User, user_id)

    @staticmethod
    def get_by_username(db: Session, username: str) -> User | None:
        return db.scalars(select(User).where(User.username == username)).first()

    @staticmethod
    def register(db: Session, req: RegisterRequest) -> User:
        if UserService.get_by_username(db, req.username):
            raise BizError("用户名已存在")
        user = User(
            username=req.username,
            nickname=req.nickname or req.username,
            email=req.email,
            password_hash=hash_password(req.password),
        )
        db.add(user)
        try:
            db.commit()
        except IntegrityError:
            db.rollback()
            raise BizError("用户名已存在")
        db.refresh(user)
        return user

    @staticmethod
    def verify_password(db: Session, user: User, raw_password: str) -> bool:
        return verify_password(raw_password, user.password_hash)

    @staticmethod
    def authenticate(db: Session, username: str, password: str) -> User:
        user = UserService.get_by_username(db, username)
        # 用户不存在与密码错误的提示保持一致，避免账号枚举
        if not user or not verify_password(password, user.password_hash):
            raise BizError("用户名或密码错误", code=401, http_status=401)
        UserService.check_access(user)
        try:
            validate_new_password(password)
        except ValueError:
            raise BizError("密码不符合生产安全要求，请先在本地修改密码或通过服务器本地管理命令重置", code=403, http_status=403)
        return user

    @staticmethod
    def check_access(user: User) -> None:
        if user.approval_status == "pending":
            raise BizError("账号正在等待管理员审核", code=40301, http_status=403)
        if user.approval_status != "approved":
            raise BizError("账号审核未通过，请联系管理员", code=40302, http_status=403)
        if not user.is_active:
            raise BizError("账号已禁用", code=40303, http_status=403)

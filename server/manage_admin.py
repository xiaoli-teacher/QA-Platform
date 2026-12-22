"""Grant the initial administrator locally; never expose this operation as an API."""
import argparse
from getpass import getpass

from sqlalchemy import select

from app.db.base import SessionLocal
from app.models.project import Project
from app.models.user import User, utcnow
from app.core.security import hash_password, validate_new_password
from app.schemas.auth import RegisterRequest


def grant_admin(db, username, password=None, *, create=False):
    username = username.strip()
    user = db.scalar(select(User).where(User.username == username).with_for_update())
    existing = select(User.id).where(User.is_admin.is_(True))
    if user is not None:
        existing = existing.where(User.id != user.id)
    if db.scalar(existing.limit(1)):
        raise ValueError("已存在其他管理员，请先确认管理员移交")
    if user is None:
        if not create or password is None:
            raise ValueError("账号不存在；新库请使用 --create 在服务器本地创建管理员")
        request = RegisterRequest(username=username, password=password)
        user = User(username=request.username, nickname=request.username, password_hash=hash_password(validate_new_password(password, strict=True)))
        db.add(user)
        db.flush()
    elif create:
        raise ValueError("账号已存在，请去掉 --create；需要重置密码时使用 --reset-password")
    if password is not None and not create:
        validate_new_password(password, strict=True)
        user.password_hash = hash_password(password)
    user.is_admin, user.is_active, user.approval_status = True, True, "approved"
    user.reviewed_by, user.reviewed_at = user.id, utcnow()
    user.review_note = "服务器本地初始化管理员"
    user.session_version += 1
    db.query(Project).filter(Project.owner_id == 0).update({Project.owner_id: user.id}, synchronize_session=False)
    db.commit()
    return user


def reset_password(db, username, password):
    user = db.scalar(select(User).where(User.username == username.strip()).with_for_update())
    if user is None:
        raise ValueError("账号不存在")
    user.password_hash = hash_password(validate_new_password(password, strict=True))
    user.session_version += 1
    db.commit()
    return user


def main():
    parser = argparse.ArgumentParser(description="本地初始化唯一管理员，保留原有密码")
    parser.add_argument("--username", required=True)
    mode = parser.add_mutually_exclusive_group()
    mode.add_argument("--reset-password", action="store_true", help="仅重置指定账号密码，保留审核状态与角色")
    mode.add_argument("--create", action="store_true", help="仅新库使用，在公开网站前本地创建管理员")
    args = parser.parse_args()
    password = None
    if args.reset_password or args.create:
        password = getpass("新密码（至少 12 位，含字母和数字）：")
        if password != getpass("再次输入新密码："):
            parser.exit(1, "两次输入不一致\n")
    with SessionLocal() as db:
        try:
            user = (reset_password(db, args.username, password) if args.reset_password else
                    grant_admin(db, args.username, password, create=args.create))
        except ValueError as exc:
            parser.exit(1, str(exc) + "\n")
        print(f"密码已更新：{user.username}，审核状态与角色保留" if args.reset_password else
              f"管理员已初始化：{user.username}，请重新登录并在上云前修改密码")


if __name__ == "__main__":
    main()

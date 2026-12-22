"""路由通用依赖。"""
from fastapi import Depends
from fastapi.security import HTTPAuthorizationCredentials, HTTPBearer
from sqlalchemy.orm import Session

import jwt as pyjwt

from ..core.exceptions import BizError
from ..core.security import decode_access_token
from ..db.base import get_db
from ..models.user import User
from ..services.user_service import UserService
from ..services.access_control import restrict_session

# auto_error=False：没有 header 时我们自己返回统一格式的 401
bearer_scheme = HTTPBearer(auto_error=False)


def get_current_user(
    credentials: HTTPAuthorizationCredentials | None = Depends(bearer_scheme),
    db: Session = Depends(get_db),
) -> User:
    if credentials is None:
        raise BizError("请先登录（缺少凭证）", code=401, http_status=401)
    try:
        payload = decode_access_token(credentials.credentials)
    except pyjwt.ExpiredSignatureError:
        raise BizError("登录已过期，请重新登录", code=401, http_status=401)
    except pyjwt.PyJWTError:
        raise BizError("登录凭证无效，请重新登录", code=401, http_status=401)
    try:
        user_id = int(payload["sub"])
    except (KeyError, ValueError, TypeError):
        raise BizError("登录凭证无效，请重新登录", code=401, http_status=401)
    user = UserService.get_by_id(db, user_id)
    if not user:
        raise BizError("用户不存在或已禁用", code=401, http_status=401)
    UserService.check_access(user)
    if payload.get("ver", 0) != user.session_version:
        raise BizError("登录已失效，请重新登录", code=401, http_status=401)
    restrict_session(db, user)
    return user


def get_admin_user(user: User = Depends(get_current_user)) -> User:
    if not user.is_admin:
        raise BizError("仅管理员可执行此操作", code=403, http_status=403)
    return user

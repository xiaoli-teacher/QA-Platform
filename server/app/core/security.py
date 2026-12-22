"""安全模块：密码哈希 + JWT 签发/校验。"""
from datetime import datetime, timedelta, timezone

import jwt
from passlib.context import CryptContext

from .config import settings

pwd_context = CryptContext(schemes=["bcrypt"], deprecated="auto")


def validate_new_password(raw: str, *, strict=False) -> str:
    if len(raw.encode("utf-8")) > 72:
        raise ValueError("密码的 UTF-8 编码不能超过 72 字节")
    if (strict or settings.ENV == "prod") and (len(raw) < 12 or not any(c.isalpha() for c in raw) or not any(c.isdigit() for c in raw)):
        raise ValueError("生产环境密码至少 12 位，且需要包含字母和数字")
    return raw


def hash_password(raw: str) -> str:
    return pwd_context.hash(raw)


def verify_password(raw: str, hashed: str) -> bool:
    return pwd_context.verify(raw, hashed)


def create_access_token(subject: str, expires_minutes: int | None = None, *, session_version: int = 0) -> str:
    """subject 统一放用户 id 字符串，payload 里再带常用字段。"""
    now = datetime.now(timezone.utc)
    expire = now + timedelta(
        minutes=expires_minutes or settings.ACCESS_TOKEN_EXPIRE_MINUTES
    )
    payload = {"sub": subject, "iat": now, "exp": expire, "type": "access", "ver": session_version}
    return jwt.encode(payload, settings.SECRET_KEY, algorithm=settings.JWT_ALGORITHM)


def decode_access_token(token: str) -> dict:
    """校验失败抛 jwt.PyJWTError，由调用方（deps）转成 401。"""
    return jwt.decode(token, settings.SECRET_KEY, algorithms=[settings.JWT_ALGORITHM])

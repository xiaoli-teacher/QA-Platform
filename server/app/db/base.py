"""数据库连接与会话。

SQLAlchemy 2.0 风格（DeclarativeBase + Mapped）。
FastAPI 的路由函数是同步 def 时会自动跑在线程池里，
配合每请求一个 Session，可以安全使用同步 ORM；等量级上来再评估切 asyncmy。
"""
from collections.abc import Generator

from sqlalchemy import create_engine
from sqlalchemy.orm import DeclarativeBase, Session, sessionmaker

from ..core.config import settings


class Base(DeclarativeBase):
    """所有模型的基类。各领域模型 import 本模块即可被 alembic 发现。"""


def _build_engine(url: str):
    if settings.is_sqlite or url.startswith("sqlite"):
        # FastAPI 多线程 + SQLite：必须放开同线程检查
        return create_engine(
            url,
            connect_args={"check_same_thread": False},
            pool_pre_ping=True,
        )
    return create_engine(url, pool_pre_ping=True, pool_size=10, max_overflow=20, pool_recycle=3600)


engine = _build_engine(settings.DATABASE_URL)

SessionLocal = sessionmaker(bind=engine, autoflush=False, expire_on_commit=False)


def get_db() -> Generator[Session, None, None]:
    """FastAPI 依赖：每请求一个 Session，用完自动关闭。"""
    db = SessionLocal()
    try:
        yield db
    finally:
        db.close()

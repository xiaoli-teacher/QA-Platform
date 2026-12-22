"""环境变量模型。

scope：project_id=0 表示全局共享；>0 表示某项目私有。
执行时优先级：内置变量 < 全局 < 项目 < 上一条用例提取的变量。

新表：dev 模式重启后端会自动建表（checkfirst），无需手动 SQL。
"""
from datetime import datetime, timezone

from sqlalchemy import DateTime, Integer, String, Text, func, UniqueConstraint
from sqlalchemy.orm import Mapped, mapped_column

from ..db.base import Base


def utcnow() -> datetime:
    return datetime.now(timezone.utc).replace(tzinfo=None)


class EnvVar(Base):
    __tablename__ = "env_vars"
    __table_args__ = (UniqueConstraint("project_id", "name", name="uq_env_project_name"),)

    id: Mapped[int] = mapped_column(primary_key=True, autoincrement=True)
    project_id: Mapped[int] = mapped_column(Integer, default=0, server_default="0", index=True)
    name: Mapped[str] = mapped_column(String(64), nullable=False)
    value: Mapped[str] = mapped_column(Text, default="")  # TEXT 不加 server_default（MySQL 限制）
    description: Mapped[str] = mapped_column(Text, default="")
    created_at: Mapped[datetime] = mapped_column(
        DateTime, default=utcnow, server_default=func.now(), nullable=False
    )
    updated_at: Mapped[datetime] = mapped_column(
        DateTime, default=utcnow, onupdate=utcnow, server_default=func.now()
    )

    def to_dict(self) -> dict:
        return {
            "id": self.id,
            "scope": "全局" if self.project_id == 0 else "项目",
            "project_id": self.project_id,
            "name": self.name,
            "value": self.value or "",
            "description": self.description or "",
            "updated_at": self.updated_at.strftime("%Y-%m-%d %H:%M:%S") if self.updated_at else "",
        }

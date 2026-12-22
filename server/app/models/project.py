"""项目领域模型。

P2：项目是接口用例的分组单位，带 base_url 公共前缀，
用例 URL 只写路径（/api/xxx），执行时自动拼接。

普通账号按 owner 隔离，管理员可管理全部项目。
"""
from datetime import datetime, timezone

from sqlalchemy import DateTime, String, Text, func
from sqlalchemy.orm import Mapped, mapped_column

from ..db.base import Base


def utcnow() -> datetime:
    return datetime.now(timezone.utc).replace(tzinfo=None)


class Project(Base):
    __tablename__ = "projects"

    id: Mapped[int] = mapped_column(primary_key=True, autoincrement=True)
    name: Mapped[str] = mapped_column(String(64), unique=True, nullable=False)
    base_url: Mapped[str] = mapped_column(String(255), default="", server_default="")
    description: Mapped[str] = mapped_column(Text, default="")
    # 注意：TEXT/JSON 列在 MySQL 中不允许 DDL 默认值，只能用 Python 侧 default；
    # String 列可以用 server_default（VARCHAR 允许）。
    owner_id: Mapped[int] = mapped_column(default=0, server_default="0", index=True)
    created_at: Mapped[datetime] = mapped_column(
        DateTime, default=utcnow, server_default=func.now(), nullable=False
    )
    updated_at: Mapped[datetime] = mapped_column(
        DateTime, default=utcnow, onupdate=utcnow, server_default=func.now()
    )

    def to_dict(self, case_count: int | None = None) -> dict:
        data = {
            "id": self.id,
            "name": self.name,
            "base_url": self.base_url or "",
            "description": self.description or "",
            "owner_id": self.owner_id,
            "created_at": self.created_at.strftime("%Y-%m-%d %H:%M:%S") if self.created_at else "",
        }
        if case_count is not None:
            data["case_count"] = case_count
        return data

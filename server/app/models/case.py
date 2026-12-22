"""接口用例领域模型。

一个 ApiCase = 一次 HTTP 请求 + 一组断言。
headers / params / body / assertions 都用 JSON 列存储，
结构由 app/schemas/case.py 校验，执行引擎消费。

未来协议测试（游戏 TCP/UDP）复用本表的思路：
新增 protocol 字段（http/tcp/udp...）+ 对应的执行适配器。
"""
from datetime import datetime

from sqlalchemy import Boolean, DateTime, Index, Integer, JSON, String, Text, false, func
from sqlalchemy.orm import Mapped, mapped_column

from ..db.base import Base
from .project import utcnow


class ApiCase(Base):
    __tablename__ = "api_cases"

    id: Mapped[int] = mapped_column(primary_key=True, autoincrement=True)
    project_id: Mapped[int] = mapped_column(index=True, nullable=False)
    name: Mapped[str] = mapped_column(String(128), nullable=False)
    method: Mapped[str] = mapped_column(String(10), default="GET", server_default="GET")
    url: Mapped[str] = mapped_column(String(500), nullable=False)
    headers: Mapped[dict] = mapped_column(JSON, default=dict)  # MySQL 的 JSON/TEXT 列不允许 DDL 默认值
    params: Mapped[dict] = mapped_column(JSON, default=dict)
    body_type: Mapped[str] = mapped_column(String(10), default="none", server_default="none")  # none/json/raw
    body: Mapped[str] = mapped_column(Text, default="")
    timeout_s: Mapped[int] = mapped_column(Integer, default=10, server_default="10")
    assertions: Mapped[list] = mapped_column(JSON, default=list)
    enabled: Mapped[bool] = mapped_column(Boolean, default=True, nullable=False)
    archived: Mapped[bool] = mapped_column(Boolean, default=False, server_default=false(), nullable=False)
    sort: Mapped[int] = mapped_column(Integer, default=0, server_default="0")
    created_at: Mapped[datetime] = mapped_column(
        DateTime, default=utcnow, server_default=func.now(), nullable=False
    )
    updated_at: Mapped[datetime] = mapped_column(
        DateTime, default=utcnow, onupdate=utcnow, server_default=func.now()
    )

    def to_dict(self) -> dict:
        return {
            "id": self.id,
            "project_id": self.project_id,
            "name": self.name,
            "method": self.method,
            "url": self.url,
            "headers": self.headers or {},
            "params": self.params or {},
            "body_type": self.body_type or "none",
            "body": self.body or "",
            "timeout_s": self.timeout_s or 10,
            "assertions": self.assertions or [],
            "enabled": bool(self.enabled),
            "sort": self.sort,
            "updated_at": self.updated_at.strftime("%Y-%m-%d %H:%M:%S") if self.updated_at else "",
        }


Index("ix_api_cases_project_archived_sort", ApiCase.project_id, ApiCase.archived, ApiCase.sort, ApiCase.id.desc())

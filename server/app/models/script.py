"""测试脚本模型。

script：脚本本身（项目归属、Python 代码、描述）
script_runs：每次执行的输出 / 结果 / 耗时，便于回溯

脚本用途：数据准备、复杂断言、多步流程编排——弥补纯 HTTP 用例表达不了的场景。
新表由 dev 模式启动自动创建，无需手动 SQL。
"""
from datetime import datetime, timezone

from sqlalchemy import DateTime, Integer, JSON, String, Text, func
from sqlalchemy.orm import Mapped, mapped_column

from ..db.base import Base


def utcnow() -> datetime:
    return datetime.now(timezone.utc).replace(tzinfo=None)


class Script(Base):
    __tablename__ = "scripts"

    id: Mapped[int] = mapped_column(primary_key=True, autoincrement=True)
    project_id: Mapped[int] = mapped_column(Integer, index=True)
    name: Mapped[str] = mapped_column(String(64), nullable=False)
    description: Mapped[str] = mapped_column(Text, default="")
    code: Mapped[str] = mapped_column(Text, default="")  # TEXT 不加 server_default（MySQL 限制）
    created_at: Mapped[datetime] = mapped_column(
        DateTime, default=utcnow, server_default=func.now(), nullable=False
    )
    updated_at: Mapped[datetime] = mapped_column(
        DateTime, default=utcnow, onupdate=utcnow, server_default=func.now()
    )

    def to_dict(self, with_code: bool = False) -> dict:
        data = {
            "id": self.id,
            "project_id": self.project_id,
            "name": self.name,
            "description": self.description or "",
            "updated_at": self.updated_at.strftime("%Y-%m-%d %H:%M:%S") if self.updated_at else "",
        }
        if with_code:
            data["code"] = self.code or ""
        return data


class ScriptRun(Base):
    __tablename__ = "script_runs"

    id: Mapped[int] = mapped_column(primary_key=True, autoincrement=True)
    script_id: Mapped[int] = mapped_column(Integer, index=True)
    # success 正常结束 / failed 脚本抛异常 / error 超时等平台级异常
    status: Mapped[str] = mapped_column(String(16), default="success", index=True)
    output: Mapped[str] = mapped_column(Text, default="")
    result: Mapped[dict] = mapped_column(JSON, default=None, nullable=True)
    error: Mapped[str] = mapped_column(Text, default="")
    duration_ms: Mapped[int] = mapped_column(Integer, default=0)
    created_at: Mapped[datetime] = mapped_column(
        DateTime, default=utcnow, server_default=func.now(), nullable=False, index=True
    )

    def to_dict(self) -> dict:
        return {
            "id": self.id,
            "script_id": self.script_id,
            "status": self.status,
            "output": self.output or "",
            "result": self.result,
            "error": self.error or "",
            "duration_ms": self.duration_ms or 0,
            "created_at": self.created_at.strftime("%Y-%m-%d %H:%M:%S") if self.created_at else "",
        }

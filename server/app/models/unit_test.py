"""P7 单元测试模型：在平台里保存并运行 Python 单元测试（pytest）。

unit_test_cases：单元测试代码（pytest 风格的 test_*.py）
unit_test_runs ：每次执行的结果摘要与完整输出，便于回溯

新表由 dev 模式启动自动 create_all，无需手动建表。
"""
from datetime import datetime, timezone

from sqlalchemy import DateTime, Integer, String, Text, func
from sqlalchemy.orm import Mapped, mapped_column

from ..db.base import Base


def utcnow() -> datetime:
    return datetime.now(timezone.utc).replace(tzinfo=None)


class UnitTestCase(Base):
    __tablename__ = "unit_test_cases"

    id: Mapped[int] = mapped_column(primary_key=True, autoincrement=True)
    project_id: Mapped[int] = mapped_column(Integer, index=True)
    name: Mapped[str] = mapped_column(String(128), nullable=False)
    code: Mapped[str] = mapped_column(Text, default="")  # TEXT 不加 server_default（MySQL 限制）
    description: Mapped[str] = mapped_column(Text, default="")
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


class UnitTestRun(Base):
    __tablename__ = "unit_test_runs"

    id: Mapped[int] = mapped_column(primary_key=True, autoincrement=True)
    case_id: Mapped[int] = mapped_column(Integer, index=True)
    # success 全部通过 / failed 存在失败或错误 / error 平台级异常（超时等）
    status: Mapped[str] = mapped_column(String(16), default="success", index=True)
    passed: Mapped[int] = mapped_column(Integer, default=0)
    failed: Mapped[int] = mapped_column(Integer, default=0)
    errors: Mapped[int] = mapped_column(Integer, default=0)
    skipped: Mapped[int] = mapped_column(Integer, default=0)
    total: Mapped[int] = mapped_column(Integer, default=0)
    duration_ms: Mapped[int] = mapped_column(Integer, default=0)
    output: Mapped[str] = mapped_column(Text, default="")  # pytest 完整文本输出
    created_at: Mapped[datetime] = mapped_column(
        DateTime, default=utcnow, server_default=func.now(), nullable=False, index=True
    )

    def to_dict(self, with_output: bool = False) -> dict:
        data = {
            "id": self.id,
            "case_id": self.case_id,
            "status": self.status,
            "passed": self.passed or 0,
            "failed": self.failed or 0,
            "errors": self.errors or 0,
            "skipped": self.skipped or 0,
            "total": self.total or 0,
            "duration_ms": self.duration_ms or 0,
            "created_at": self.created_at.strftime("%Y-%m-%d %H:%M:%S") if self.created_at else "",
        }
        if with_output:
            data["output"] = self.output or ""
        return data

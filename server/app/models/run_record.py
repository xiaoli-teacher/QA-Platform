"""执行记录模型。

每次执行用例落一条：完整请求/响应快照 + 断言结果，
是后续统计（通过率/趋势）、测试报告、失败回放的数据来源。
"""
from datetime import datetime

from sqlalchemy import DateTime, Integer, JSON, String, Text, func, Index
from sqlalchemy.orm import Mapped, mapped_column

from ..db.base import Base


class RunRecord(Base):
    __tablename__ = "run_records"

    id: Mapped[int] = mapped_column(primary_key=True, autoincrement=True)
    case_id: Mapped[int | None] = mapped_column(index=True)  # debug 试跑时为空
    project_id: Mapped[int | None] = mapped_column(Integer, index=True)
    case_name: Mapped[str] = mapped_column(String(128), default="", server_default="")
    status: Mapped[str] = mapped_column(String(16), index=True)  # success / failed / error
    status_code: Mapped[int | None] = mapped_column(Integer)
    duration_ms: Mapped[int] = mapped_column(Integer, default=0, server_default="0")
    request_snapshot: Mapped[dict] = mapped_column(JSON, default=dict)  # JSON/TEXT 列不允许 DDL 默认值
    response_snapshot: Mapped[dict] = mapped_column(JSON, default=dict)
    assertion_results: Mapped[list] = mapped_column(JSON, default=list)
    error_message: Mapped[str] = mapped_column(Text, default="")
    created_at: Mapped[datetime] = mapped_column(
        DateTime, default=func.now(), server_default=func.now(), nullable=False, index=True
    )

    def to_dict(self, with_snapshot: bool = False) -> dict:
        data = {
            "id": self.id,
            "case_id": self.case_id,
            "project_id": self.project_id,
            "case_name": self.case_name,
            "status": self.status,
            "status_code": self.status_code,
            "duration_ms": self.duration_ms or 0,
            "error_message": self.error_message or "",
            "created_at": self.created_at.strftime("%Y-%m-%d %H:%M:%S") if self.created_at else "",
        }
        if with_snapshot:
            data["request"] = self.request_snapshot or {}
            data["response"] = self.response_snapshot or {}
            data["assertions"] = self.assertion_results or []
            data["error_kind"] = data["response"].get("error_kind")
        if with_snapshot:
            from ..services.redaction import redact
            return redact(data)
        return data


# 统计常用查询：按项目+时间倒序
Index("ix_run_records_project_created", RunRecord.project_id, RunRecord.created_at)

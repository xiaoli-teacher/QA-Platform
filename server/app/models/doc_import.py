"""策划案/文档导入模型。

doc_imports：一次导入 = 一条记录（原始文本 + LLM 生成的测试点 JSON）。
测试点不直接进用例表，人工勾选后经 convert 转为用例草稿（enabled=False）。
"""
from datetime import datetime, timezone

from sqlalchemy import DateTime, Integer, JSON, String, Text, func
from sqlalchemy.orm import Mapped, mapped_column

from ..db.base import Base


def utcnow() -> datetime:
    return datetime.now(timezone.utc).replace(tzinfo=None)


class DocImport(Base):
    __tablename__ = "doc_imports"

    id: Mapped[int] = mapped_column(primary_key=True, autoincrement=True)
    project_id: Mapped[int] = mapped_column(Integer, index=True)
    filename: Mapped[str] = mapped_column(String(255), default="")
    content: Mapped[str] = mapped_column(Text, default="")   # 送进 LLM 的文本（截断后）
    points: Mapped[list] = mapped_column(JSON, default=list)  # LLM 生成的测试点
    point_count: Mapped[int] = mapped_column(Integer, default=0)
    case_ids: Mapped[list] = mapped_column(JSON, default=list)  # 转用例后回填
    created_at: Mapped[datetime] = mapped_column(
        DateTime, default=utcnow, server_default=func.now(), nullable=False, index=True
    )

    def to_dict(self, with_content: bool = False) -> dict:
        data = {
            "id": self.id,
            "project_id": self.project_id,
            "filename": self.filename,
            "points": self.points or [],
            "point_count": self.point_count or 0,
            "case_ids": self.case_ids or [],
            "created_at": self.created_at.strftime("%Y-%m-%d %H:%M:%S") if self.created_at else "",
        }
        if with_content:
            data["content"] = self.content or ""
        return data

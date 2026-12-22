"""批量执行任务模型。

一次「批量执行 / 异步回归」对应一条记录：
- API 收到请求后创建 pending 记录并把任务丢给 Celery，立即返回，不再阻塞 HTTP
- Worker 每跑完一条用例就 commit 一次进度（done/total），前端轮询本表画进度条
- 历史批次从 results 读取快照，新批次逐条保存到 batch_steps
"""
from datetime import datetime

from sqlalchemy import DateTime, Integer, JSON, String, Text, func
from sqlalchemy.orm import Mapped, mapped_column

from ..db.base import Base


class BatchRun(Base):
    __tablename__ = "batch_runs"

    id: Mapped[int] = mapped_column(primary_key=True, autoincrement=True)
    project_id: Mapped[int] = mapped_column(Integer, index=True)
    name: Mapped[str] = mapped_column(String(128), default="批量执行", server_default="批量执行")
    trigger: Mapped[str] = mapped_column(String(16), default="manual", server_default="manual")  # manual / scheduled / replay
    # pending -> running -> success(全部通过) / failed(存在失败) / error(任务级异常)
    status: Mapped[str] = mapped_column(String(16), default="pending", index=True)
    total: Mapped[int] = mapped_column(Integer, default=0, server_default="0")
    done: Mapped[int] = mapped_column(Integer, default=0, server_default="0")
    success: Mapped[int] = mapped_column(Integer, default=0, server_default="0")
    failed: Mapped[int] = mapped_column(Integer, default=0, server_default="0")
    error: Mapped[int] = mapped_column(Integer, default=0, server_default="0")
    celery_task_id: Mapped[str] = mapped_column(String(64), default="", server_default="")
    results: Mapped[list] = mapped_column(JSON, default=list)  # JSON 列不允许 DDL 默认值
    error_message: Mapped[str] = mapped_column(Text, default="")
    created_at: Mapped[datetime] = mapped_column(
        DateTime, default=func.now(), server_default=func.now(), nullable=False, index=True
    )
    finished_at: Mapped[datetime | None] = mapped_column(DateTime, nullable=True)

    def to_dict(self, with_results: bool = False) -> dict:
        total = self.total or 0
        done = self.done or 0
        data = {
            "id": self.id,
            "project_id": self.project_id,
            "name": self.name,
            "trigger": self.trigger,
            "status": self.status,
            "total": total,
            "done": done,
            "success": self.success or 0,
            "failed": self.failed or 0,
            "error": self.error or 0,
            "pass_rate": round((self.success or 0) / total * 100, 1) if done == total and total else 0.0,
            "celery_task_id": self.celery_task_id or "",
            "error_message": self.error_message or "",
            "created_at": self.created_at.strftime("%Y-%m-%d %H:%M:%S") if self.created_at else "",
            "finished_at": self.finished_at.strftime("%Y-%m-%d %H:%M:%S") if self.finished_at else "",
        }
        if with_results:
            data["results"] = self.results or []
        return data

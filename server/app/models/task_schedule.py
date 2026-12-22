"""定时回归计划模型。

一个项目可以有多个定时计划（如"每天凌晨 2 点跑全量回归"），
Worker 内置的调度线程按 cron 表达式到点派发批量执行任务，
产生的 batch_runs.trigger = 'scheduled'，与手动执行区分。
"""
from datetime import datetime

from sqlalchemy import Boolean, DateTime, Integer, String, Text, func
from sqlalchemy.orm import Mapped, mapped_column

from ..db.base import Base


class TaskSchedule(Base):
    __tablename__ = "task_schedules"

    id: Mapped[int] = mapped_column(primary_key=True, autoincrement=True)
    project_id: Mapped[int] = mapped_column(Integer, index=True)
    name: Mapped[str] = mapped_column(String(128), default="定时回归", server_default="定时回归")
    cron: Mapped[str] = mapped_column(String(64), nullable=False)  # 5 段标准 cron：分 时 日 月 周
    enabled: Mapped[bool] = mapped_column(Boolean, default=True, server_default="1")
    last_run_id: Mapped[int | None] = mapped_column(Integer, nullable=True)  # 最近一次触发的批量任务
    next_fire_at: Mapped[datetime | None] = mapped_column(DateTime, nullable=True, index=True)
    description: Mapped[str] = mapped_column(Text, default="")
    created_at: Mapped[datetime] = mapped_column(
        DateTime, default=func.now(), server_default=func.now(), nullable=False
    )
    updated_at: Mapped[datetime] = mapped_column(
        DateTime, default=func.now(), server_default=func.now(), onupdate=func.now(), nullable=False
    )

    def to_dict(self) -> dict:
        return {
            "id": self.id,
            "project_id": self.project_id,
            "name": self.name,
            "cron": self.cron,
            "enabled": bool(self.enabled),
            "last_run_id": self.last_run_id,
            "next_fire_at": self.next_fire_at.strftime("%Y-%m-%d %H:%M:%S") if self.next_fire_at else "",
            "description": self.description or "",
            "created_at": self.created_at.strftime("%Y-%m-%d %H:%M:%S") if self.created_at else "",
        }

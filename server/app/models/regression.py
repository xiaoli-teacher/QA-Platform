"""回归套件、定时计划关联和批量执行持久化记录。"""
from datetime import datetime

from sqlalchemy import DateTime, JSON, String, UniqueConstraint
from sqlalchemy.orm import Mapped, mapped_column

from ..db.base import Base


class RegressionSuite(Base):
    __tablename__ = "regression_suites"
    __table_args__ = (UniqueConstraint("project_id", "name", name="uq_regression_suite_project_name"),)

    id: Mapped[int] = mapped_column(primary_key=True)
    project_id: Mapped[int] = mapped_column(index=True)
    name: Mapped[str] = mapped_column(String(80))
    case_ids: Mapped[list[int]] = mapped_column(JSON)

    def to_dict(self):
        return {"id": self.id, "project_id": self.project_id, "name": self.name, "case_ids": self.case_ids}


class ScheduleSuite(Base):
    __tablename__ = "regression_schedule_suites"

    schedule_id: Mapped[int] = mapped_column(primary_key=True, autoincrement=False)
    suite_id: Mapped[int] = mapped_column(index=True)


class BatchExecution(Base):
    __tablename__ = "batch_executions"

    batch_id: Mapped[int] = mapped_column(primary_key=True, autoincrement=False)
    case_ids: Mapped[list[int]] = mapped_column(JSON)
    activity_at: Mapped[datetime] = mapped_column(DateTime, index=True)


class BatchCaseSnapshot(Base):
    __tablename__ = "batch_case_snapshots"

    batch_id: Mapped[int] = mapped_column(primary_key=True, autoincrement=False)
    cases: Mapped[list[dict]] = mapped_column(JSON)


class BatchStep(Base):
    __tablename__ = "batch_steps"

    batch_id: Mapped[int] = mapped_column(primary_key=True, autoincrement=False)
    position: Mapped[int] = mapped_column(primary_key=True, autoincrement=False)
    result: Mapped[dict] = mapped_column(JSON)


class BatchReplay(Base):
    __tablename__ = "batch_replays"

    batch_id: Mapped[int] = mapped_column(primary_key=True, autoincrement=False)
    source_batch_id: Mapped[int] = mapped_column(index=True)

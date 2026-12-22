"""命名环境、定时计划绑定与批次目标快照。"""
from sqlalchemy import JSON, String, UniqueConstraint
from sqlalchemy.orm import Mapped, mapped_column

from ..db.base import Base


class ProjectEnvironment(Base):
    __tablename__ = "project_environments"
    __table_args__ = (
        UniqueConstraint("project_id", "name", name="uq_project_environment_name"),
        {"sqlite_autoincrement": True},
    )

    id: Mapped[int] = mapped_column(primary_key=True)
    project_id: Mapped[int] = mapped_column(index=True)
    name: Mapped[str] = mapped_column(String(80))
    base_url: Mapped[str] = mapped_column(String(255))
    variables: Mapped[dict[str, str]] = mapped_column(JSON)
    revision: Mapped[int] = mapped_column(default=1)

    def describe(self):
        return {"id": self.id, "name": self.name, "base_url": self.base_url, "revision": self.revision}


class ScheduleEnvironment(Base):
    __tablename__ = "schedule_environments"

    schedule_id: Mapped[int] = mapped_column(primary_key=True, autoincrement=False)
    environment_id: Mapped[int] = mapped_column(index=True)


class BatchTarget(Base):
    __tablename__ = "batch_targets"

    batch_id: Mapped[int] = mapped_column(primary_key=True, autoincrement=False)
    environment_id: Mapped[int | None]
    name: Mapped[str] = mapped_column(String(80))
    base_url: Mapped[str] = mapped_column(String(255))
    revision: Mapped[int | None]

    def describe(self):
        return {"id": self.environment_id, "name": self.name, "base_url": self.base_url, "revision": self.revision}

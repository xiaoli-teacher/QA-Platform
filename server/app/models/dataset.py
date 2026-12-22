"""Reusable request templates and their parameter data."""
from datetime import datetime

from sqlalchemy import DateTime, Integer, JSON, String, Text, UniqueConstraint
from sqlalchemy.dialects.mysql import MEDIUMTEXT
from sqlalchemy.orm import Mapped, mapped_column

from ..db.base import Base
from .project import utcnow


class CaseDataset(Base):
    __tablename__ = "case_datasets"
    __table_args__ = (UniqueConstraint("project_id", "name", name="uq_case_dataset_project_name"),)

    id: Mapped[int] = mapped_column(primary_key=True)
    project_id: Mapped[int] = mapped_column(index=True)
    name: Mapped[str] = mapped_column(String(80))
    template: Mapped[dict] = mapped_column(JSON)
    rows_json: Mapped[str] = mapped_column(Text().with_variant(MEDIUMTEXT(), "mysql"))
    row_count: Mapped[int] = mapped_column(Integer)
    revision: Mapped[int] = mapped_column(Integer, default=1)
    updated_at: Mapped[datetime] = mapped_column(DateTime, default=utcnow, onupdate=utcnow)

    def to_dict(self, detail=False):
        data = {"id": self.id, "project_id": self.project_id, "name": self.name,
                "row_count": self.row_count, "revision": self.revision,
                "updated_at": self.updated_at.isoformat(timespec="seconds") + "Z"}
        if detail:
            data.update(template=self.template, rows=self.rows_json)
        return data

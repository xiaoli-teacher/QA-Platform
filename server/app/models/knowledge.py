"""项目知识、测试 Skill 与 AI 调用记录。"""
from datetime import datetime

from sqlalchemy import Boolean, DateTime, Integer, JSON, String, Text
from sqlalchemy.orm import Mapped, mapped_column

from ..db.base import Base
from .project import utcnow


class KnowledgeDocument(Base):
    __tablename__ = "knowledge_documents"

    id: Mapped[int] = mapped_column(primary_key=True)
    project_id: Mapped[int] = mapped_column(Integer, index=True)
    title: Mapped[str] = mapped_column(String(160))
    category: Mapped[str] = mapped_column(String(32), default="需求文档")
    content: Mapped[str] = mapped_column(Text)
    filename: Mapped[str] = mapped_column(String(255), default="")
    enabled: Mapped[bool] = mapped_column(Boolean, default=True)
    revision: Mapped[int] = mapped_column(Integer, default=1)
    updated_at: Mapped[datetime] = mapped_column(DateTime, default=utcnow, onupdate=utcnow)

    def to_dict(self, with_content=False):
        data = {"id": self.id, "project_id": self.project_id, "title": self.title,
                "category": self.category, "filename": self.filename, "enabled": self.enabled,
                "revision": self.revision, "chars": len(self.content),
                "updated_at": self.updated_at.isoformat(timespec="seconds") + "Z"}
        if with_content:
            data["content"] = self.content
        return data


class TestSkill(Base):
    __tablename__ = "test_skills"

    id: Mapped[int] = mapped_column(primary_key=True)
    project_id: Mapped[int] = mapped_column(Integer, index=True)
    name: Mapped[str] = mapped_column(String(100))
    task: Mapped[str] = mapped_column(String(32))
    instructions: Mapped[str] = mapped_column(Text)
    enabled: Mapped[bool] = mapped_column(Boolean, default=True)
    revision: Mapped[int] = mapped_column(Integer, default=1)

    def to_dict(self):
        return {"id": self.id, "project_id": self.project_id, "name": self.name,
                "task": self.task, "instructions": self.instructions,
                "enabled": self.enabled, "revision": self.revision}


class AiRun(Base):
    __tablename__ = "ai_runs"

    id: Mapped[int] = mapped_column(primary_key=True)
    project_id: Mapped[int] = mapped_column(Integer, index=True)
    owner_id: Mapped[int] = mapped_column(Integer, index=True)
    parent_id: Mapped[int | None] = mapped_column(Integer, nullable=True)
    task: Mapped[str] = mapped_column(String(32))
    question: Mapped[str] = mapped_column(Text)
    answer: Mapped[str] = mapped_column(Text)
    context: Mapped[dict] = mapped_column(JSON, default=dict)
    created_at: Mapped[datetime] = mapped_column(DateTime, default=utcnow)

    def to_dict(self, detail=True):
        data = {"id": self.id, "project_id": self.project_id, "parent_id": self.parent_id,
                "task": self.task, "question": self.question if detail else self.question[:80],
                "created_at": self.created_at.isoformat(timespec="seconds") + "Z"}
        if detail:
            data.update(answer=self.answer, context=self.context)
        return data


class DocGenerationContext(Base):
    __tablename__ = "doc_generation_contexts"

    import_id: Mapped[int] = mapped_column(Integer, primary_key=True)
    context: Mapped[dict] = mapped_column(JSON, default=dict)

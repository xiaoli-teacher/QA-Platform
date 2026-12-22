"""Project knowledge, test skills and QA conversations."""
from typing import Literal

from fastapi import APIRouter, Depends, Query
from pydantic import BaseModel, ConfigDict, Field
from sqlalchemy import select, update
from sqlalchemy.orm import Session

from ...core.exceptions import BizError
from ...core.response import ok
from ...db.base import get_db
from ...models.knowledge import AiRun, KnowledgeDocument, TestSkill
from ...services.llm import achat
from ...services.qa_context import qa_context
from ..deps import get_current_user
from .projects import _get_project_or_404

router = APIRouter(prefix="/projects/{project_id}", tags=["QA 助手"])


class Entry(BaseModel):
    model_config = ConfigDict(str_strip_whitespace=True)

    title: str = Field(min_length=1, max_length=160)
    content: str = Field(min_length=1, max_length=16000)
    category: str = Field(default="需求文档", min_length=1, max_length=32)
    task: Literal["all", "ask", "generate"] = "all"
    enabled: bool = True


class Question(BaseModel):
    model_config = ConfigDict(str_strip_whitespace=True)

    question: str = Field(min_length=1, max_length=4000)
    parent_id: int | None = None


Kind = Literal["knowledge", "skills"]
MODELS = {"knowledge": KnowledgeDocument, "skills": TestSkill}


def entry_data(kind, row):
    return row.to_dict(with_content=True) if kind == "knowledge" else row.to_dict()


def get_entry(db, project_id, kind, entry_id):
    row = db.get(MODELS[kind], entry_id)
    if row is None or row.project_id != project_id:
        raise BizError("条目不存在", code=404, http_status=404)
    return row


def save_entry(db, project_id, kind, payload, row=None):
    if kind == "skills":
        if len(payload.title) > 100 or len(payload.content) > 1200:
            raise BizError("Skill 名称最多 100 字，方法最多 1200 字", code=422, http_status=422)
        fields = {"name": payload.title, "instructions": payload.content, "task": payload.task}
    else:
        fields = {"title": payload.title, "content": payload.content, "category": payload.category}
    if row is None:
        row = MODELS[kind](project_id=project_id)
        db.add(row)
    else:
        row.revision += 1
    for key, value in fields.items():
        setattr(row, key, value)
    row.enabled = payload.enabled
    db.commit()
    return ok(entry_data(kind, row))


@router.get("/qa-assets/{kind}")
def entries(project_id: int, kind: Kind, page: int = Query(1, ge=1, le=100000),
            db: Session = Depends(get_db), _user=Depends(get_current_user)):
    _get_project_or_404(db, project_id)
    model = MODELS[kind]
    rows = db.scalars(select(model).where(model.project_id == project_id)
                      .order_by(model.id.desc()).offset((page - 1) * 20).limit(21)).all()
    return ok({"items": [entry_data(kind, row) for row in rows[:20]], "more": len(rows) > 20})


@router.post("/qa-assets/{kind}")
def create_entry(project_id: int, kind: Kind, payload: Entry,
                 db: Session = Depends(get_db), _user=Depends(get_current_user)):
    _get_project_or_404(db, project_id)
    return save_entry(db, project_id, kind, payload)


@router.put("/qa-assets/{kind}/{entry_id}")
def update_entry(project_id: int, kind: Kind, entry_id: int, payload: Entry,
                 db: Session = Depends(get_db), _user=Depends(get_current_user)):
    return save_entry(db, project_id, kind, payload, get_entry(db, project_id, kind, entry_id))


@router.delete("/qa-assets/{kind}/{entry_id}")
def delete_entry(project_id: int, kind: Kind, entry_id: int,
                 db: Session = Depends(get_db), _user=Depends(get_current_user)):
    db.delete(get_entry(db, project_id, kind, entry_id))
    db.commit()
    return ok()


def get_run(db, project_id, owner_id, run_id, lock=False):
    run = db.get(AiRun, run_id, with_for_update=lock)
    if run is None or run.project_id != project_id or run.owner_id != owner_id:
        raise BizError("问答记录不存在", code=404, http_status=404)
    return run


@router.get("/qa-runs")
def history(project_id: int, db: Session = Depends(get_db), user=Depends(get_current_user)):
    _get_project_or_404(db, project_id)
    rows = db.scalars(select(AiRun).where(AiRun.project_id == project_id, AiRun.owner_id == user.id)
                      .order_by(AiRun.id.desc()).limit(30))
    return ok([row.to_dict(detail=False) for row in rows])


@router.get("/qa-runs/{run_id}")
def detail(project_id: int, run_id: int, db: Session = Depends(get_db), user=Depends(get_current_user)):
    chain = []
    while run_id is not None and len(chain) < 30:
        run = get_run(db, project_id, user.id, run_id)
        chain.append(run.to_dict())
        run_id = run.parent_id
    return ok(chain[::-1])


@router.delete("/qa-runs/{run_id}")
def delete_run(project_id: int, run_id: int, db: Session = Depends(get_db),
               user=Depends(get_current_user)):
    run = get_run(db, project_id, user.id, run_id, lock=True)
    db.execute(update(AiRun).where(
        AiRun.project_id == project_id, AiRun.owner_id == user.id, AiRun.parent_id == run_id
    ).values(parent_id=run.parent_id))
    db.delete(run)
    db.commit()
    return ok()


@router.post("/qa-runs")
async def ask(project_id: int, payload: Question, db: Session = Depends(get_db),
              user=Depends(get_current_user)):
    _get_project_or_404(db, project_id)
    owner_id = user.id
    parent_id = payload.parent_id
    previous = []
    while parent_id is not None and len(previous) < 3:
        run = get_run(db, project_id, owner_id, parent_id)
        previous.append((run.question[:1200], run.answer[:2000]))
        parent_id = run.parent_id
    query = payload.question + ("\n" + previous[0][0] if previous else "")
    context, references = qa_context(db, project_id, "ask", query)
    db.rollback()
    messages = [{"role": "system", "content": (
        "你是 QA 测试助手，帮助梳理需求、功能验证、回归覆盖和测试结果。"
        "区分项目资料和通用建议，资料不足时说明缺口。引用时标注资料标题。"
    )}]
    for question, answer in reversed(previous):
        messages.extend([{"role": "user", "content": question}, {"role": "assistant", "content": answer}])
    answer = await achat([*messages, *references, {"role": "user", "content": payload.question}])
    _get_project_or_404(db, project_id)
    if payload.parent_id is not None:
        get_run(db, project_id, owner_id, payload.parent_id, lock=True)
    run = AiRun(project_id=project_id, owner_id=owner_id, parent_id=payload.parent_id,
                task="ask", question=payload.question, answer=answer, context=context)
    db.add(run)
    db.commit()
    return ok(run.to_dict())

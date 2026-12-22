"""项目管理接口。"""
from fastapi import APIRouter, Depends
from sqlalchemy import func as sa_func
from sqlalchemy.orm import Session

from ...core.exceptions import BizError
from ...core.response import ok
from ...db.base import get_db
from ...models.case import ApiCase
from ...models.project import Project
from ...models.doc_import import DocImport
from ...models.environment import ProjectEnvironment, ScheduleEnvironment
from ...models.knowledge import AiRun, DocGenerationContext, KnowledgeDocument, TestSkill
from ...models.regression import RegressionSuite, ScheduleSuite
from ...models.task_schedule import TaskSchedule
from ...schemas.case import ProjectIn, ProjectUpdate
from ..deps import get_current_user

router = APIRouter(prefix="/projects", tags=["项目管理"])


def _get_project_or_404(db: Session, project_id: int, lock=False) -> Project:
    p = db.get(Project, project_id, with_for_update=lock)
    if not p:
        raise BizError("项目不存在", code=404, http_status=404)
    return p


@router.get("")
def list_projects(
    keyword: str = "",
    db: Session = Depends(get_db),
    _user=Depends(get_current_user),
):
    q = db.query(Project)
    if keyword.strip():
        q = q.filter(Project.name.contains(keyword.strip()))
    projects = q.order_by(Project.id.desc()).all()
    # 一次查出各项目用例数，避免 N+1
    counts = dict(
        db.query(ApiCase.project_id, sa_func.count(ApiCase.id))
        .filter(ApiCase.archived.is_(False))
        .group_by(ApiCase.project_id)
        .all()
    )
    return ok([p.to_dict(case_count=counts.get(p.id, 0)) for p in projects])


@router.post("")
def create_project(payload: ProjectIn, db: Session = Depends(get_db), user=Depends(get_current_user)):
    if db.query(Project).filter(Project.name == payload.name).first():
        raise BizError("项目名称已存在")
    p = Project(name=payload.name, base_url=payload.base_url.strip(),
                description=payload.description, owner_id=user.id)
    db.add(p)
    db.commit()
    return ok(p.to_dict(case_count=0), message="创建成功")


@router.put("/{project_id}")
def update_project(project_id: int, payload: ProjectUpdate,
                   db: Session = Depends(get_db), _user=Depends(get_current_user)):
    p = _get_project_or_404(db, project_id)
    data = payload.model_dump(exclude_unset=True)
    if "name" in data and data["name"] != p.name:
        if db.query(Project).filter(Project.name == data["name"]).first():
            raise BizError("项目名称已存在")
    for k, v in data.items():
        setattr(p, k, v)
    db.commit()
    return ok(p.to_dict(), message="更新成功")


@router.delete("/{project_id}")
def delete_project(project_id: int, db: Session = Depends(get_db), _user=Depends(get_current_user)):
    p = _get_project_or_404(db, project_id, lock=True)
    from ...models.dataset import CaseDataset

    db.query(CaseDataset).filter(CaseDataset.project_id == project_id).delete()
    # 级联删除用例与执行记录
    db.query(ApiCase).filter(ApiCase.project_id == project_id).delete()
    from ...models.run_record import RunRecord

    db.query(RunRecord).filter(RunRecord.project_id == project_id).delete()
    imports = db.query(DocImport.id).filter(DocImport.project_id == project_id)
    db.query(DocGenerationContext).filter(DocGenerationContext.import_id.in_(imports.statement)).delete(
        synchronize_session=False
    )
    for model in (AiRun, KnowledgeDocument, TestSkill):
        db.query(model).filter(model.project_id == project_id).delete()
    schedules = db.query(TaskSchedule.id).filter(TaskSchedule.project_id == project_id)
    db.query(ScheduleEnvironment).filter(ScheduleEnvironment.schedule_id.in_(schedules.statement)).delete(
        synchronize_session=False
    )
    db.query(ScheduleSuite).filter(ScheduleSuite.schedule_id.in_(schedules.statement)).delete(
        synchronize_session=False
    )
    db.query(TaskSchedule).filter(TaskSchedule.project_id == project_id).delete()
    db.query(RegressionSuite).filter(RegressionSuite.project_id == project_id).delete()
    db.query(ProjectEnvironment).filter(ProjectEnvironment.project_id == project_id).delete()
    db.delete(p)
    db.commit()
    return ok(message="删除成功")

"""定时回归计划：CRUD + 立即执行。

cron 为 5 段标准格式（分 时 日 月 周），前端用预设生成，
也可手动输入自定义表达式。启用中的计划由 Worker 内置线程到点派发。
"""
from datetime import datetime

from fastapi import APIRouter, Depends
from pydantic import BaseModel, Field, PositiveInt, field_validator
from sqlalchemy import select
from sqlalchemy.orm import Session

from ...core.exceptions import BizError
from ...core.response import ok
from ...db.base import get_db
from ...models.environment import ScheduleEnvironment
from ...models.project import Project
from ...models.regression import ScheduleSuite
from ...models.task_schedule import TaskSchedule
from ...services.batch_execution import batch_summary, dispatch_batch, get_suite, stage_batch
from ...services.environments import get_environment, schedule_environment_id
from ..deps import get_current_user

router = APIRouter(tags=["定时回归"])


class ScheduleIn(BaseModel):
    name: str = Field(default="定时回归", max_length=128)
    cron: str = Field(max_length=64, description="5 段标准 cron：分 时 日 月 周")
    enabled: bool = True
    description: str = ""
    suite_id: PositiveInt | None = None
    environment_id: PositiveInt | None = None

    @field_validator("cron")
    @classmethod
    def _validate_cron(cls, v: str) -> str:
        from croniter import croniter

        v = v.strip()
        try:
            croniter(v, datetime.now())
        except (ValueError, KeyError) as e:
            raise ValueError(f"cron 表达式不合法：{v}（示例：30 2 * * * = 每天 02:30）") from e
        return v


def _get_schedule_or_404(db: Session, schedule_id: int) -> TaskSchedule:
    s = db.get(TaskSchedule, schedule_id, with_for_update=True)
    if not s:
        raise BizError("计划不存在", code=404, http_status=404)
    return s


def _save_binding(db: Session, schedule: TaskSchedule, suite_id: int | None) -> None:
    binding = db.get(ScheduleSuite, schedule.id)
    if suite_id is not None:
        get_suite(db, schedule.project_id, suite_id, lock=True)
        if binding is None:
            db.add(ScheduleSuite(schedule_id=schedule.id, suite_id=suite_id))
        else:
            binding.suite_id = suite_id
    elif binding is not None:
        db.delete(binding)


def _save_environment(db: Session, schedule: TaskSchedule, environment_id: int | None) -> None:
    binding = db.get(ScheduleEnvironment, schedule.id)
    if environment_id is not None:
        get_environment(db, schedule.project_id, environment_id, lock=True)
        if binding is None:
            db.add(ScheduleEnvironment(schedule_id=schedule.id, environment_id=environment_id))
        else:
            binding.environment_id = environment_id
    elif binding is not None:
        db.delete(binding)


@router.get("/projects/{project_id}/schedules")
def list_schedules(project_id: int, db: Session = Depends(get_db),
                   _user=Depends(get_current_user)):
    if not db.get(Project, project_id):
        raise BizError("项目不存在", code=404, http_status=404)
    rows = (
        db.query(TaskSchedule)
        .filter(TaskSchedule.project_id == project_id)
        .order_by(TaskSchedule.id.desc())
        .all()
    )
    ids = [row.id for row in rows]
    bindings = dict(db.execute(select(ScheduleSuite.schedule_id, ScheduleSuite.suite_id)
                               .where(ScheduleSuite.schedule_id.in_(ids))).all())
    environments = dict(db.execute(select(ScheduleEnvironment.schedule_id, ScheduleEnvironment.environment_id)
                                   .where(ScheduleEnvironment.schedule_id.in_(ids))).all())
    return ok([{**row.to_dict(), "suite_id": bindings.get(row.id), "environment_id": environments.get(row.id)}
               for row in rows])


@router.post("/projects/{project_id}/schedules")
def create_schedule(project_id: int, payload: ScheduleIn, db: Session = Depends(get_db),
                    _user=Depends(get_current_user)):
    if not db.get(Project, project_id):
        raise BizError("项目不存在", code=404, http_status=404)
    s = TaskSchedule(project_id=project_id, **payload.model_dump(exclude={"suite_id", "environment_id"}))
    if s.enabled:
        from worker.scheduler import compute_next

        s.next_fire_at = compute_next(s.cron)  # 创建即算出下次执行时间，页面可见
    db.add(s)
    db.flush()
    _save_binding(db, s, payload.suite_id)
    _save_environment(db, s, payload.environment_id)
    db.commit()
    return ok({**s.to_dict(), "suite_id": payload.suite_id, "environment_id": payload.environment_id}, message="创建成功")


@router.put("/schedules/{schedule_id}")
def update_schedule(schedule_id: int, payload: ScheduleIn, db: Session = Depends(get_db),
                    _user=Depends(get_current_user)):
    s = _get_schedule_or_404(db, schedule_id)
    for k, v in payload.model_dump(exclude={"suite_id", "environment_id"}).items():
        setattr(s, k, v)
    if s.enabled:
        from worker.scheduler import compute_next

        s.next_fire_at = compute_next(s.cron)  # 计划变更立即重算
    else:
        s.next_fire_at = None
    if "suite_id" in payload.model_fields_set:
        _save_binding(db, s, payload.suite_id)
    if "environment_id" in payload.model_fields_set:
        _save_environment(db, s, payload.environment_id)
    db.commit()
    binding = db.get(ScheduleSuite, s.id)
    return ok({**s.to_dict(), "suite_id": binding.suite_id if binding else None,
               "environment_id": schedule_environment_id(db, s.id)}, message="保存成功")


@router.delete("/schedules/{schedule_id}")
def delete_schedule(schedule_id: int, db: Session = Depends(get_db),
                    _user=Depends(get_current_user)):
    s = _get_schedule_or_404(db, schedule_id)
    _save_binding(db, s, None)
    _save_environment(db, s, None)
    db.delete(s)
    db.commit()
    return ok(message="删除成功")


@router.post("/schedules/{schedule_id}/run-now")
def run_now(schedule_id: int, db: Session = Depends(get_db),
            _user=Depends(get_current_user)):
    """不等到点，立即按该计划手动触发一次定时回归。"""
    s = _get_schedule_or_404(db, schedule_id)
    binding = db.get(ScheduleSuite, s.id)
    batch = stage_batch(db, s.project_id, f"{s.name} · 定时回归", trigger="scheduled",
                        suite_id=binding.suite_id if binding else None,
                        environment_id=schedule_environment_id(db, s.id))
    s.last_run_id = batch.id
    db.commit()
    dispatch_batch(db, batch)
    return ok(batch_summary(db, batch), message="已触发，可在任务列表查看进度")

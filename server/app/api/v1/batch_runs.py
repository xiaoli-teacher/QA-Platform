"""批量执行（Celery 异步）相关接口。

流程：POST run-async 建 pending 记录 + 派发 worker 任务并立刻返回 ->
前端轮询 GET /batch-runs/{id} 拿进度 -> 完成后 GET /detail 看明细。
"""
from typing import Literal

from fastapi import APIRouter, Depends, Query
from pydantic import BaseModel
from sqlalchemy.orm import Session

from ...core.exceptions import BizError
from ...core.response import ok
from ...db.base import get_db
from ...models.batch_run import BatchRun
from ...models.project import Project
from ...schemas.case import RunSelectedCasesIn
from ...services.execution_preflight import check_execution
from ...services.batch_execution import (
    batch_results, batch_summary, can_replay_batch, dispatch_batch, expire_stalled_runs, stage_batch, stage_replay,
)
from ..deps import get_current_user

router = APIRouter(tags=["批量执行"])


class ReplayIn(BaseModel):
    confirmed: Literal[True]


@router.post("/projects/{project_id}/cases/preflight")
def check_batch(project_id: int, payload: RunSelectedCasesIn | None = None,
                environment_id: int | None = Query(None, ge=1), db: Session = Depends(get_db),
                _user=Depends(get_current_user)):
    return ok(check_execution(db, project_id, environment_id, payload.case_ids if payload else None))


def _queue_manual_batch(db: Session, project_id: int, environment_id: int | None,
                        case_ids: list[int] | None = None):
    project = db.get(Project, project_id)
    if not project:
        raise BizError("项目不存在", code=404, http_status=404)
    action = "批量执行" if case_ids is None else "执行所选"
    run = stage_batch(db, project_id, f"{project.name} · {action}", trigger="manual",
                      environment_id=environment_id, case_ids=case_ids)
    db.commit()
    dispatch_batch(db, run)
    return ok(batch_summary(db, run), message="任务已提交，可在「任务调度」页查看进度")


@router.post("/projects/{project_id}/cases/run-async")
def run_async(project_id: int, environment_id: int | None = Query(None, ge=1), db: Session = Depends(get_db),
              _user=Depends(get_current_user)):
    """异步执行项目下全部启用用例。"""
    return _queue_manual_batch(db, project_id, environment_id)


@router.post("/projects/{project_id}/cases/run-selected")
def run_selected(project_id: int, payload: RunSelectedCasesIn, environment_id: int | None = Query(None, ge=1),
                 db: Session = Depends(get_db), _user=Depends(get_current_user)):
    """按提交顺序异步执行所选用例。"""
    return _queue_manual_batch(db, project_id, environment_id, payload.case_ids)


@router.get("/projects/{project_id}/batch-runs")
def list_batch_runs(project_id: int, page: int = 1, page_size: int = 15,
                    status: str = "", db: Session = Depends(get_db),
                    _user=Depends(get_current_user)):
    if not db.get(Project, project_id):
        raise BizError("项目不存在", code=404, http_status=404)
    expire_stalled_runs(db, project_id=project_id)
    q = db.query(BatchRun).filter(BatchRun.project_id == project_id)
    if status.strip():  # 修复：页签筛选之前没接这个参数，切换页签数据不变
        q = q.filter(BatchRun.status == status.strip())
    total = q.count()
    items = (
        q.order_by(BatchRun.id.desc())
        .offset((max(page, 1) - 1) * page_size)
        .limit(min(page_size, 100))
        .all()
    )
    return ok({"total": total, "items": [r.to_dict() for r in items]})


@router.get("/batch-runs")
def list_all_batch_runs(page: int = 1, page_size: int = 15, status: str = "",
                        db: Session = Depends(get_db), _user=Depends(get_current_user)):
    """全局批量任务列表：不传 project_id 时展示所有项目的任务（工作台/报告中心用）。"""
    expire_stalled_runs(db)
    q = db.query(BatchRun)
    if status.strip():
        q = q.filter(BatchRun.status == status.strip())
    total = q.count()
    items = (
        q.order_by(BatchRun.id.desc())
        .offset((max(page, 1) - 1) * page_size)
        .limit(min(page_size, 100))
        .all()
    )
    return ok({"total": total, "items": [r.to_dict() for r in items]})


@router.get("/batch-runs/{run_id}")
def get_batch_run(run_id: int, db: Session = Depends(get_db),
                  _user=Depends(get_current_user)):
    """轮询接口：只返回进度摘要，不带 results 大字段。"""
    expire_stalled_runs(db, batch_id=run_id)
    run = db.get(BatchRun, run_id)
    if not run:
        raise BizError("任务不存在", code=404, http_status=404)
    return ok(batch_summary(db, run))


@router.get("/batch-runs/{run_id}/detail")
def get_batch_run_detail(run_id: int, db: Session = Depends(get_db),
                         _user=Depends(get_current_user)):
    expire_stalled_runs(db, batch_id=run_id)
    run = db.get(BatchRun, run_id)
    if not run:
        raise BizError("任务不存在", code=404, http_status=404)
    return ok({**batch_summary(db, run), "results": batch_results(db, run), "can_replay": can_replay_batch(db, run)})


@router.post("/batch-runs/{run_id}/replay")
def replay_batch(run_id: int, payload: ReplayIn, db: Session = Depends(get_db), _user=Depends(get_current_user)):
    expire_stalled_runs(db)
    run = stage_replay(db, run_id)
    db.commit()
    dispatch_batch(db, run)
    return ok(batch_summary(db, run), message="复跑任务已提交")

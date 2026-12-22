"""批量任务的提交、执行范围、结果和失联状态。"""
import logging
from copy import deepcopy
from datetime import datetime, timedelta

from sqlalchemy import and_, or_, select, update
from sqlalchemy.orm import Session

from ..core.exceptions import BizError
from ..models.batch_run import BatchRun
from ..models.case import ApiCase
from ..models.environment import BatchTarget
from ..models.project import Project, utcnow
from ..models.regression import BatchCaseSnapshot, BatchExecution, BatchReplay, BatchStep, RegressionSuite
from .environments import check_project_owner, describe_target, get_environment, resolve_batch_target
from .redaction import redact

logger = logging.getLogger(__name__)
HEARTBEAT_SECONDS = 15
STALE_SECONDS = 90


def get_suite(db: Session, project_id: int, suite_id: int, *, lock: bool = False) -> RegressionSuite:
    suite = db.get(RegressionSuite, suite_id, with_for_update=lock)
    if suite is None or suite.project_id != project_id:
        raise BizError("当前项目中找不到该回归套件", code=404, http_status=404)
    return suite


def ordered_cases(db: Session, project_id: int, case_ids: list[int] | None = None) -> list[ApiCase]:
    query = select(ApiCase).where(ApiCase.project_id == project_id, ApiCase.enabled.is_(True), ApiCase.archived.is_(False))
    if case_ids is None:
        rows = list(db.scalars(query.order_by(ApiCase.sort, ApiCase.id)))
    else:
        by_id = {case.id: case for case in db.scalars(query.where(ApiCase.id.in_(case_ids)))}
        if len(by_id) != len(case_ids):
            raise BizError("有用例已停用、删除或不属于当前项目，请检查用例列表")
        rows = [by_id[case_id] for case_id in case_ids]
    if not rows:
        raise BizError("该项目没有可执行的用例")
    return rows


def stage_batch(db: Session, project_id: int, name: str, *, trigger: str, suite_id: int | None = None,
                environment_id: int | None = None, case_ids: list[int] | None = None) -> BatchRun:
    if suite_id is not None and case_ids is not None:
        raise ValueError("同一批次只能指定一种执行范围")
    project = db.get(Project, project_id)
    if project is None:
        raise BizError("项目不存在", code=404, http_status=404)
    check_project_owner(db, project)
    suite = get_suite(db, project_id, suite_id, lock=True) if suite_id is not None else None
    env = get_environment(db, project_id, environment_id, lock=True) if environment_id is not None else None
    cases = ordered_cases(db, project_id, suite.case_ids if suite else case_ids)
    return _stage_execution(db, project_id, name, trigger, cases, describe_target(project, env))


def _stage_execution(db: Session, project_id: int, name: str, trigger: str, cases: list[ApiCase], target: dict):
    run = BatchRun(project_id=project_id, name=name[:128], trigger=trigger, status="pending", total=len(cases))
    db.add(run)
    db.flush()
    db.add(BatchExecution(batch_id=run.id, case_ids=[case.id for case in cases], activity_at=utcnow()))
    db.add(BatchCaseSnapshot(batch_id=run.id, cases=deepcopy([case.to_dict() for case in cases])))
    db.add(BatchTarget(batch_id=run.id, environment_id=target["id"], name=target["name"],
                       base_url=target["base_url"], revision=target["revision"]))
    return run


def can_replay_batch(db: Session, run: BatchRun) -> bool:
    if run.status not in ("failed", "error"):
        return False
    plan = db.get(BatchExecution, run.id)
    return bool(plan and plan.case_ids and db.get(BatchTarget, run.id))


def stage_replay(db: Session, source_id: int) -> BatchRun:
    source = db.get(BatchRun, source_id, with_for_update=True)
    if source is None:
        raise BizError("原批次不存在", code=404, http_status=404)
    if not can_replay_batch(db, source):
        raise BizError("仅已失败或异常、且保存了执行范围的批次可复跑", code=409, http_status=409)
    active = db.scalar(
        select(BatchRun.id).join(BatchReplay, BatchReplay.batch_id == BatchRun.id)
        .where(BatchReplay.source_batch_id == source_id, BatchRun.status.in_(("pending", "running")))
        .limit(1).with_for_update()
    )
    if active is not None:
        raise BizError(f"复跑批次 #{active} 正在排队或执行", code=409, http_status=409)
    project = db.get(Project, source.project_id)
    if project is None:
        raise BizError("原项目已删除", code=404, http_status=404)
    try:
        target, _ = resolve_batch_target(db, project, source.id)
    except BizError as exc:
        raise BizError("原批次的执行环境已修改或删除，请按当前环境提交新批次", code=409, http_status=409) from exc
    plan = db.get(BatchExecution, source.id)
    cases = ordered_cases(db, project.id, plan.case_ids)
    run = _stage_execution(db, project.id, f"复跑 #{source.id} · {source.name}", "replay", cases, target)
    db.add(BatchReplay(batch_id=run.id, source_batch_id=source.id))
    return run


def dispatch_batch(db: Session, run: BatchRun) -> None:
    """批次须先提交到数据库，再发布消息。"""
    from worker.tasks import execute_batch

    try:
        task = execute_batch.delay(run.id)
    except Exception:
        logger.exception("批次 %s 派发失败", run.id)
        message = f"批次 #{run.id} 提交失败，请检查 Redis 后再试"
        marked = db.execute(update(BatchRun).where(
            BatchRun.id == run.id, BatchRun.status == "pending"
        ).values(status="error", error_message=message, finished_at=datetime.now()))
        db.commit()
        db.refresh(run)
        if marked.rowcount:
            raise BizError(message, code=3, http_status=503)
        return
    run.celery_task_id = task.id
    db.commit()
    db.refresh(run)


def batch_results(db: Session, run: BatchRun) -> list[dict]:
    if run.results:
        return redact(run.results)
    return redact(list(db.scalars(select(BatchStep.result).where(BatchStep.batch_id == run.id)
                                  .order_by(BatchStep.position))))


def batch_summary(db: Session, run: BatchRun) -> dict:
    target = db.get(BatchTarget, run.id)
    replay = db.get(BatchReplay, run.id) if run.trigger == "replay" else None
    return {**run.to_dict(), "environment": target.describe() if target else None,
            "has_case_snapshot": db.get(BatchCaseSnapshot, run.id) is not None,
            "source_batch_id": replay.source_batch_id if replay else None}


def expire_stalled_runs(db: Session, *, project_id: int | None = None, batch_id: int | None = None) -> None:
    deadline = utcnow() - timedelta(seconds=STALE_SECONDS)
    active = or_(BatchRun.status == "running",
                 and_(BatchRun.status == "pending", BatchRun.celery_task_id == ""))
    query = (select(BatchRun.id).join(BatchExecution, BatchExecution.batch_id == BatchRun.id)
             .where(active, BatchExecution.activity_at < deadline))
    if project_id is not None:
        query = query.where(BatchRun.project_id == project_id)
    if batch_id is not None:
        query = query.where(BatchRun.id == batch_id)
    for run_id in db.scalars(query.order_by(BatchRun.id).limit(50)).all():
        run = db.get(BatchRun, run_id, populate_existing=True, with_for_update=True)
        plan = db.get(BatchExecution, run_id, populate_existing=True, with_for_update=True)
        if (run and plan and plan.activity_at < deadline
                and (run.status == "running" or (run.status == "pending" and not run.celery_task_id))):
            run.error_message = ("Worker 已失联，已完成的结果仍可查看，请确认被测服务状态后重跑"
                                 if run.status == "running" else "任务派发未确认，请检查队列后重跑")
            run.status = "error"
            run.finished_at = datetime.now()
        db.commit()

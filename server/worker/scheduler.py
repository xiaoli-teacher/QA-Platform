"""Worker 内置定时调度，同一计划的触发时刻只领取一次。"""
import logging
import threading
import time
from datetime import datetime

from croniter import croniter
from sqlalchemy import or_, select, update

from app.core.exceptions import BizError
from app.models.batch_run import BatchRun
from app.models.regression import ScheduleSuite
from app.models.task_schedule import TaskSchedule
from app.services.batch_execution import dispatch_batch, expire_stalled_runs, stage_batch
from app.services.environments import schedule_environment_id

logger = logging.getLogger(__name__)

SCAN_INTERVAL_SECONDS = 20


def compute_next(cron: str, base: datetime | None = None) -> datetime:
    """按 cron 表达式计算下一次触发时间（本地时间）。"""
    return croniter(cron, base or datetime.now()).get_next(datetime)


def fire_due(session_factory) -> int:
    fired = 0
    with session_factory() as db:
        expire_stalled_runs(db)
        now = datetime.now()
        ids = db.scalars(select(TaskSchedule.id).where(
            TaskSchedule.enabled.is_(True),
            or_(TaskSchedule.next_fire_at.is_(None), TaskSchedule.next_fire_at <= now),
        )).all()
        db.rollback()
        for schedule_id in ids:
            try:
                schedule = db.get(TaskSchedule, schedule_id, populate_existing=True, with_for_update=True)
                if not schedule or not schedule.enabled or (schedule.next_fire_at and schedule.next_fire_at > now):
                    db.rollback()
                    continue
                due_at = schedule.next_fire_at
                claim = db.execute(update(TaskSchedule).where(
                    TaskSchedule.id == schedule_id, TaskSchedule.enabled.is_(True),
                    TaskSchedule.next_fire_at == due_at, TaskSchedule.cron == schedule.cron,
                ).values(next_fire_at=compute_next(schedule.cron, now)))
                if claim.rowcount != 1:
                    db.rollback()
                    continue
                if due_at is None:
                    db.commit()
                    continue

                binding = db.get(ScheduleSuite, schedule_id)
                name = f"{schedule.name} · 定时回归"[:128]
                try:
                    batch = stage_batch(db, schedule.project_id, name, trigger="scheduled",
                                        suite_id=binding.suite_id if binding else None,
                                        environment_id=schedule_environment_id(db, schedule_id))
                except BizError as exc:
                    batch = BatchRun(project_id=schedule.project_id, name=name, trigger="scheduled",
                                     status="error", error_message=exc.message, finished_at=datetime.now())
                    db.add(batch)
                    db.flush()
                schedule.last_run_id = batch.id
                # 计划下次时间和本次批次在同一事务里提交。
                db.commit()
                if batch.status == "pending":
                    dispatch_batch(db, batch)
                    fired += 1
                    logger.info("计划 %s 已派发批次 %s", schedule.id, batch.id)
            except BizError as exc:
                logger.warning("计划 %s 派发失败：%s", schedule_id, exc.message)
                db.rollback()
            except Exception:
                logger.exception("计划 %s 触发失败", schedule_id)
                db.rollback()
    return fired


def _loop(session_factory) -> None:
    logger.info("定时回归调度线程已启动，每 %s 秒扫描一次", SCAN_INTERVAL_SECONDS)
    while True:
        try:
            fire_due(session_factory)
        except Exception:
            logger.exception("调度扫描异常")
        time.sleep(SCAN_INTERVAL_SECONDS)


def start_scheduler_thread(session_factory=None) -> threading.Thread:
    if session_factory is None:
        from app.db.base import SessionLocal as session_factory
    thread = threading.Thread(target=_loop, args=(session_factory,), daemon=True, name="qa-scheduler")
    thread.start()
    return thread

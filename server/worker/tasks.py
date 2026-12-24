"""Celery 批次执行与探活。"""
import logging
import httpx
from copy import deepcopy
from datetime import datetime
from threading import Event, Thread

from sqlalchemy import update

from app.models.batch_run import BatchRun
from app.models.project import Project, utcnow
from app.models.regression import BatchCaseSnapshot, BatchExecution, BatchStep
from app.models.run_record import RunRecord
from app.services.batch_execution import HEARTBEAT_SECONDS, ordered_cases
from app.services.environments import check_project_owner, load_variables, resolve_batch_target
from app.services.executor import execute_case, summarize

from .celery_app import celery_app

logger = logging.getLogger(__name__)


@celery_app.task(name="worker.ping")
def ping() -> str:
    return "pong"


def _running_batch(db, batch_id):
    run = db.get(BatchRun, batch_id, populate_existing=True, with_for_update=True)
    return run if run and run.status == "running" else None


def _heartbeat(session_factory, batch_id, stop):
    while not stop.wait(HEARTBEAT_SECONDS):
        try:
            with session_factory() as db:
                if not _running_batch(db, batch_id):
                    return
                plan = db.get(BatchExecution, batch_id)
                if plan is not None:
                    plan.activity_at = utcnow()
                db.commit()
        except Exception:
            logger.exception("批次 %s 心跳更新失败", batch_id)


def _run_batch(batch_run_id: int) -> dict:
    """每个批次只领取一次。逐条提交结果，Worker 失联后可查看已经保存的步骤。"""
    from app.db.base import SessionLocal

    db = SessionLocal()
    stop = Event()
    heartbeat = None
    claimed = False
    client = None
    try:
        claim = db.execute(update(BatchRun).where(
            BatchRun.id == batch_run_id, BatchRun.status == "pending"
        ).values(status="running"))
        if claim.rowcount != 1:
            return {"ok": False, "skipped": True, "error": "批次已领取、已结束或不存在"}
        claimed = True
        run = db.get(BatchRun, batch_run_id)
        plan = db.get(BatchExecution, batch_run_id)
        if plan is None:
            # 升级前已排队的批次仍能执行。
            plan = BatchExecution(batch_id=batch_run_id, case_ids=[], activity_at=utcnow())
            db.add(plan)
        plan.activity_at = utcnow()
        db.commit()

        heartbeat = Thread(target=_heartbeat, args=(SessionLocal, batch_run_id, stop), daemon=True)
        heartbeat.start()
        project = db.get(Project, run.project_id)
        if project is None:
            raise ValueError("项目已删除")
        target, environment = resolve_batch_target(db, project, batch_run_id)
        snapshot = db.get(BatchCaseSnapshot, batch_run_id)
        cases = (deepcopy(snapshot.cases) if snapshot is not None else
                 [case.to_dict() for case in ordered_cases(db, run.project_id, plan.case_ids or None)])
        variables = load_variables(db, run.project_id, environment)
        # 释放数据库连接后再请求被测服务。
        db.rollback()
        run = _running_batch(db, batch_run_id)
        if not run:
            return {"ok": False, "error": "批次已结束"}
        run.total = len(cases)
        db.commit()

        results = []
        counts = {"success": 0, "failed": 0, "error": 0}
        client = httpx.Client()
        for position, case in enumerate(cases, start=1):
            check_project_owner(db, project)
            db.rollback()
            result = execute_case(case, base_url=target["base_url"], variables=variables,
                                  relative_only=target["id"] is not None, client=client)
            extracted = result.get("extracted") or {}
            result["response"]["extracted"] = extracted
            result["response"]["environment"] = target
            variables.update(extracted)
            result.update(case_id=case["id"], case_name=case["name"])
            counts[result["status"]] += 1

            run = _running_batch(db, batch_run_id)
            if not run:
                return {"ok": False, "error": "批次已结束"}
            db.add(BatchStep(batch_id=batch_run_id, position=position, result=result))
            db.add(RunRecord(
                case_id=case["id"], project_id=run.project_id, case_name=case["name"],
                status=result["status"], status_code=result["status_code"], duration_ms=result["duration_ms"],
                request_snapshot=result["request"],
                response_snapshot={**result["response"], "error_kind": result.get("error_kind")},
                assertion_results=result["assertions"], error_message=result["error_message"],
            ))
            run.done = position
            run.success, run.failed, run.error = (counts[key] for key in ("success", "failed", "error"))
            if position == len(cases):
                run.status = "success" if not (run.failed or run.error) else "failed"
                run.finished_at = datetime.now()
            db.get(BatchExecution, batch_run_id).activity_at = utcnow()
            db.commit()
            results.append(result)

        return {"ok": True, "summary": summarize(results)}
    except Exception as exc:
        logger.exception("批量任务 %s 执行异常", batch_run_id)
        db.rollback()
        if claimed:
            try:
                run = _running_batch(db, batch_run_id)
                if run is not None:
                    run.status = "error"
                    run.error_message = str(exc) if isinstance(exc, ValueError) else getattr(
                        exc, "message", "任务执行异常，请查看 Worker 日志"
                    )
                    run.finished_at = datetime.now()
                    db.commit()
            except Exception:
                logger.exception("批量任务 %s 状态回写失败", batch_run_id)
        return {"ok": False, "error": str(exc)}
    finally:
        stop.set()
        if client is not None:
            client.close()
        db.close()


@celery_app.task(name="worker.execute_batch")
def execute_batch(batch_run_id: int) -> dict:
    return _run_batch(batch_run_id)

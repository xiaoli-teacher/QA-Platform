"""统计看板数据接口（全局 + 单项目）。

全部基于 run_records / batch_runs 实时聚合，不另建汇总表：
数据量到百万级再考虑预聚合。SQLite / MySQL 都用 func.date() 按天分组。

同一个指标既提供全局路由（/stats/xxx?project_id= 可选），
也保留旧的单项目路由（/projects/{id}/stats/xxx）以兼容已有调用。
"""
from datetime import datetime, timedelta

from fastapi import APIRouter, Depends
from sqlalchemy import case, func, select
from sqlalchemy.orm import Session, aliased

from ...core.exceptions import BizError
from ...core.response import ok
from ...db.base import get_db
from ...models.batch_run import BatchRun
from ...models.case import ApiCase
from ...models.project import Project
from ...models.run_record import RunRecord
from ...services.batch_execution import expire_stalled_runs
from ..deps import get_current_user

router = APIRouter(tags=["统计看板"])


def _check_project(db: Session, project_id: int | None) -> None:
    if project_id is not None and not db.get(Project, project_id):
        raise BizError("项目不存在", code=404, http_status=404)


def _overview(db: Session, project_id: int | None) -> dict:
    case_q = db.query(func.count(ApiCase.id)).filter(ApiCase.archived.is_(False))
    run_q = db.query(func.count(RunRecord.id))
    ok_q = db.query(func.count(RunRecord.id)).filter(RunRecord.status == "success")
    today_q = db.query(func.count(RunRecord.id)).filter(
        RunRecord.created_at >= func.current_date()
    )
    batch_q = db.query(func.count(BatchRun.id))
    if project_id is not None:
        case_q = case_q.filter(ApiCase.project_id == project_id)
        run_q = run_q.filter(RunRecord.project_id == project_id)
        ok_q = ok_q.filter(RunRecord.project_id == project_id)
        today_q = today_q.filter(RunRecord.project_id == project_id)
        batch_q = batch_q.filter(BatchRun.project_id == project_id)

    total_runs = run_q.scalar() or 0
    total_ok = ok_q.scalar() or 0
    failed_filter = [RunRecord.status == "failed"]
    error_filter = [RunRecord.status == "error"]
    if project_id is not None:
        failed_filter.append(RunRecord.project_id == project_id)
        error_filter.append(RunRecord.project_id == project_id)

    return {
        "total_cases": case_q.scalar() or 0,
        "total_projects": (db.query(func.count(Project.id)).scalar() or 0)
        if project_id is None else 1,
        "total_runs": total_runs,
        "today_runs": today_q.scalar() or 0,
        "success_runs": total_ok,
        "failed_runs": db.query(func.count(RunRecord.id)).filter(*failed_filter).scalar() or 0,
        "error_runs": db.query(func.count(RunRecord.id)).filter(*error_filter).scalar() or 0,
        "total_batches": batch_q.scalar() or 0,
        "pass_rate": round(total_ok / total_runs * 100, 1) if total_runs else 0.0,
    }


def _trend(db: Session, project_id: int | None, days: int) -> list[dict]:
    days = max(1, min(days, 90))
    today = db.scalar(select(func.current_date()))
    since = datetime.combine(today - timedelta(days=days - 1), datetime.min.time())
    q = (
        db.query(func.date(RunRecord.created_at).label("d"), RunRecord.status, func.count(RunRecord.id))
        .filter(RunRecord.created_at >= since)
    )
    if project_id is not None:
        q = q.filter(RunRecord.project_id == project_id)
    rows = q.group_by("d", RunRecord.status).all()

    buckets: dict[str, dict] = {}
    for d, status, cnt in rows:
        b = buckets.setdefault(str(d)[:10], {"total": 0, "success": 0, "failed": 0, "error": 0})
        b["total"] += cnt
        key = status if status in ("success", "failed", "error") else "error"
        b[key] += cnt

    result = []
    for i in range(days):
        d = (today - timedelta(days=days - 1 - i)).isoformat()
        b = buckets.get(d, {"total": 0, "success": 0, "failed": 0, "error": 0})
        result.append({
            "date": d,
            **b,
            "pass_rate": round(b["success"] / b["total"] * 100, 1) if b["total"] else 0.0,
        })
    return result


def _ranking(db: Session, project_id: int | None, limit: int) -> list[dict]:
    is_ok = case((RunRecord.status == "success", 1), else_=0)
    is_failed = case((RunRecord.status == "failed", 1), else_=0)
    is_error = case((RunRecord.status == "error", 1), else_=0)
    q = db.query(
        RunRecord.case_id,
        func.count(RunRecord.id).label("total"),
        func.sum(is_ok).label("success"),
        func.sum(is_failed).label("failed"),
        func.sum(is_error).label("error"),
        func.max(RunRecord.id).label("latest_id"),
        RunRecord.project_id,
    )
    if project_id is not None:
        q = q.filter(RunRecord.project_id == project_id)
    legacy_name = case((RunRecord.case_id.is_(None), RunRecord.case_name), else_=None)
    grouped = q.group_by(RunRecord.project_id, RunRecord.case_id, legacy_name).subquery()
    latest = aliased(RunRecord)
    rows = (db.query(grouped.c.case_id, func.coalesce(ApiCase.name, latest.case_name),
                     grouped.c.total, grouped.c.success, grouped.c.failed, grouped.c.error)
            .select_from(grouped)
            .join(latest, latest.id == grouped.c.latest_id)
            .outerjoin(ApiCase, (ApiCase.id == grouped.c.case_id) & (ApiCase.project_id == grouped.c.project_id)
                       & ApiCase.archived.is_(False))
            .order_by((grouped.c.failed + grouped.c.error).desc(), grouped.c.total.desc(), grouped.c.latest_id.desc())
            .limit(max(1, min(limit, 50))).all())

    items = [
        {
            "case_id": r[0], "case_name": r[1] or "已删除用例",
            "total": r[2] or 0, "success": r[3] or 0, "failed": r[4] or 0, "error": r[5] or 0,
            "pass_rate": round((r[3] or 0) / r[2] * 100, 1) if r[2] else 0.0,
        }
        for r in rows
    ]
    return items


def _recent(db: Session, project_id: int | None, limit: int, attention_only: bool = False) -> list[dict]:
    q = db.query(BatchRun)
    if project_id is not None:
        q = q.filter(BatchRun.project_id == project_id)
    if attention_only:
        q = q.filter(BatchRun.status.in_(("failed", "error")))
    rows = q.order_by(BatchRun.id.desc()).limit(max(1, min(limit, 20))).all()
    return [r.to_dict() for r in rows]


def _insights(db: Session, project_id: int | None) -> dict:
    """多维数据洞察：结果分布 / 项目健康度 / 响应耗时。均以 run_records 实时聚合。"""
    # 1) 执行结果分布
    dist_q = db.query(RunRecord.status, func.count(RunRecord.id))
    if project_id is not None:
        dist_q = dist_q.filter(RunRecord.project_id == project_id)
    distribution = {"success": 0, "failed": 0, "error": 0}
    for status, cnt in dist_q.group_by(RunRecord.status).all():
        key = status if status in distribution else "error"
        distribution[key] += cnt or 0

    # 2) 项目健康度（按项目聚合，全局视角最有意义）
    is_ok = case((RunRecord.status == "success", 1), else_=0)
    health_q = db.query(
        RunRecord.project_id, func.count(RunRecord.id), func.sum(is_ok)
    )
    if project_id is not None:
        health_q = health_q.filter(RunRecord.project_id == project_id)
    rows = health_q.group_by(RunRecord.project_id).all()
    names = {p.id: p.name for p in db.query(Project.id, Project.name).all()}
    health = []
    for pid, total, ok_cnt in rows:
        total = total or 0
        ok_cnt = ok_cnt or 0
        health.append({
            "project_id": pid,
            "project_name": names.get(pid, "未归属项目"),
            "total": total,
            "success": ok_cnt,
            "pass_rate": round(ok_cnt / total * 100, 1) if total else 0.0,
        })
    health.sort(key=lambda x: x["total"], reverse=True)

    # 3) 响应耗时：取最近 2000 条有效记录在 Python 侧算 avg / P95 / 最慢用例
    dur_q = db.query(RunRecord.duration_ms, RunRecord.case_name).filter(RunRecord.duration_ms > 0)
    if project_id is not None:
        dur_q = dur_q.filter(RunRecord.project_id == project_id)
    pairs = dur_q.order_by(RunRecord.id.desc()).limit(2000).all()
    values = sorted((d or 0) for d, _ in pairs)
    slowest = max(pairs, key=lambda x: x[0] or 0) if pairs else None
    duration = {
        "sample": len(values),
        "avg_ms": round(sum(values) / len(values)) if values else 0,
        "p95_ms": values[min(int(len(values) * 0.95), len(values) - 1)] if values else 0,
        "max_ms": values[-1] if values else 0,
        "slowest_case": (slowest[1] or "已删除用例") if slowest else "-",
    }

    return {"distribution": distribution, "project_health": health[:10], "duration": duration}


# ---------- 全局路由（project_id 不传 = 全部项目）----------

@router.get("/stats/overview")
def stats_overview(project_id: int | None = None, db: Session = Depends(get_db),
                   _user=Depends(get_current_user)):
    _check_project(db, project_id)
    return ok(_overview(db, project_id))


@router.get("/stats/trend")
def stats_trend_global(project_id: int | None = None, days: int = 7, db: Session = Depends(get_db),
                       _user=Depends(get_current_user)):
    _check_project(db, project_id)
    return ok(_trend(db, project_id, days))


@router.get("/stats/case-ranking")
def stats_ranking_global(project_id: int | None = None, limit: int = 10, db: Session = Depends(get_db),
                         _user=Depends(get_current_user)):
    _check_project(db, project_id)
    return ok(_ranking(db, project_id, limit))


@router.get("/stats/recent-batches")
def stats_recent_global(project_id: int | None = None, limit: int = 5, attention_only: bool = False,
                        db: Session = Depends(get_db),
                        _user=Depends(get_current_user)):
    _check_project(db, project_id)
    if attention_only:
        expire_stalled_runs(db, project_id=project_id)
    return ok(_recent(db, project_id, limit, attention_only))


@router.get("/stats/insights")
def stats_insights(project_id: int | None = None, db: Session = Depends(get_db),
                   _user=Depends(get_current_user)):
    """工作台数据洞察：结果分布 + 项目健康度 + 响应耗时。"""
    _check_project(db, project_id)
    return ok(_insights(db, project_id))


# ---------- 兼容旧的单项目路由 ----------

@router.get("/projects/{project_id}/stats/trend")
def stats_trend(project_id: int, days: int = 7, db: Session = Depends(get_db),
                _user=Depends(get_current_user)):
    _check_project(db, project_id)
    return ok(_trend(db, project_id, days))


@router.get("/projects/{project_id}/stats/case-ranking")
def stats_case_ranking(project_id: int, limit: int = 10, db: Session = Depends(get_db),
                       _user=Depends(get_current_user)):
    _check_project(db, project_id)
    return ok(_ranking(db, project_id, limit))


@router.get("/projects/{project_id}/stats/recent-batches")
def stats_recent_batches(project_id: int, limit: int = 5, db: Session = Depends(get_db),
                         _user=Depends(get_current_user)):
    _check_project(db, project_id)
    return ok(_recent(db, project_id, limit))

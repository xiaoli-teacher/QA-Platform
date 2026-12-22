"""P4.1：全局统计接口 + insights 数据洞察 + 全局批量任务列表。"""
from .conftest import register_and_login
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

from sqlalchemy import func, select

from app.db.base import get_db
from app.main import app
from app.models.batch_run import BatchRun
from app.models.project import Project
from app.models.run_record import RunRecord


def _token(client, username="insightuser"):
    r = register_and_login(client, json={"username": username, "password": "test123"})
    if r.status_code not in (200, 201):
        r = client.post("/api/v1/auth/login", json={"username": username, "password": "test123"})
    return r.json()["data"]["access_token"]


def _db(client):
    return next(app.dependency_overrides[get_db]())


def test_global_stats_and_insights(client):
    token = _token(client)
    h = {"Authorization": f"Bearer {token}"}
    db = _db(client)

    p1 = Project(name="洞察A", base_url="http://a")
    p2 = Project(name="洞察B", base_url="http://b")
    db.add_all([p1, p2])
    db.commit()
    db.refresh(p1)
    db.refresh(p2)

    now = db.scalar(select(func.now()))
    db.add_all([
        RunRecord(project_id=p1.id, case_name="c1", status="success", duration_ms=100, created_at=now),
        RunRecord(project_id=p1.id, case_name="c2", status="failed", duration_ms=300, created_at=now),
        RunRecord(project_id=p2.id, case_name="c3", status="success", duration_ms=200, created_at=now),
    ])
    db.add_all([
        BatchRun(project_id=p1.id, name="A任务", status="success", total=2, done=2,
                 success=1, failed=1, created_at=now),
        BatchRun(project_id=p2.id, name="B任务", status="success", total=1, done=1,
                 success=1, created_at=now),
    ])
    db.commit()

    # 全局概览
    ov = client.get("/api/v1/stats/overview", headers=h).json()["data"]
    assert ov["total_runs"] == 3 and ov["total_projects"] == 2
    assert ov["success_runs"] == 2 and ov["failed_runs"] == 1
    assert ov["total_batches"] == 2

    # 全局趋势 vs 单项目趋势
    trend = client.get("/api/v1/stats/trend", headers=h).json()["data"]
    assert sum(x["total"] for x in trend) == 3
    one = client.get(f"/api/v1/stats/trend?project_id={p1.id}", headers=h).json()["data"]
    assert sum(x["total"] for x in one) == 2

    # 全局洞察
    ins = client.get("/api/v1/stats/insights", headers=h).json()["data"]
    assert ins["distribution"] == {"success": 2, "failed": 1, "error": 0}
    assert len(ins["project_health"]) == 2
    by_name = {x["project_name"]: x for x in ins["project_health"]}
    assert by_name["洞察A"]["pass_rate"] == 50.0
    assert by_name["洞察B"]["pass_rate"] == 100.0
    assert ins["duration"]["sample"] == 3
    assert ins["duration"]["avg_ms"] == 200
    assert ins["duration"]["p95_ms"] == 300
    assert ins["duration"]["slowest_case"] == "c2"

    ins1 = client.get(f"/api/v1/stats/insights?project_id={p2.id}", headers=h).json()["data"]
    assert ins1["distribution"]["success"] == 1
    assert len(ins1["project_health"]) == 1

    # 全局任务列表
    runs = client.get("/api/v1/batch-runs", headers=h).json()["data"]
    assert runs["total"] == 2
    assert {r["name"] for r in runs["items"]} == {"A任务", "B任务"}
    assert client.get("/api/v1/batch-runs?status=failed", headers=h).json()["data"]["total"] == 0

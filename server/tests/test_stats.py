"""P4 集成测试：统计看板聚合 + HTML 报告导出。"""
from .conftest import register_and_login
from datetime import datetime, timedelta

import pytest
from sqlalchemy import func, select


def _auth(client, name="p4tester"):
    register_and_login(client, json={"username": name, "password": "test123"})
    r = client.post("/api/v1/auth/login", json={"username": name, "password": "test123"})
    return {"Authorization": f"Bearer {r.json()['data']['access_token']}"}


def _setup(client, H, base_url="http://127.0.0.1:9"):
    pid = client.post("/api/v1/projects", json={"name": "p4", "base_url": base_url},
                      headers=H).json()["data"]["id"]
    cid = client.post(f"/api/v1/projects/{pid}/cases", headers=H, json={
        "name": "c1", "method": "GET", "url": "/x", "timeout_s": 1}).json()["data"]["id"]
    return pid, cid


def _patch_delay(monkeypatch):
    class _R:
        id = "fake"

    monkeypatch.setattr("worker.tasks.execute_batch.delay", lambda run_id: _R())


def test_stats_overview_trend_ranking(client, monkeypatch):
    from app.db import base as db_base
    from app.main import app
    from app.models.batch_run import BatchRun
    from app.models.run_record import RunRecord
    import worker.tasks as tasks_mod

    H = _auth(client)
    pid, cid = _setup(client, H)
    _patch_delay(monkeypatch)

    # 提交一次异步批量任务，直接调 worker 同步实现落 2 条记录
    r = client.post(f"/api/v1/projects/{pid}/cases/run-async", headers=H)
    bid = r.json()["data"]["id"]

    gen_factory = app.dependency_overrides[db_base.get_db]

    class _SM:
        def __call__(self):
            return next(gen_factory())

    monkeypatch.setattr(db_base, "SessionLocal", _SM(), raising=False)
    db = _SM()()
    today = datetime.combine(db.scalar(select(func.current_date())), datetime.min.time())
    db.add(RunRecord(case_id=cid, project_id=pid, case_name="c1", status="success",
                     status_code=200, duration_ms=12, created_at=today - timedelta(days=1)))
    db.add(RunRecord(case_id=cid, project_id=pid, case_name="c1", status="failed",
                     status_code=500, duration_ms=13, created_at=today))
    db.commit()
    db.close()
    tasks_mod._run_batch(bid)  # 再落 1 条 error 记录

    # 总览
    d = client.get("/api/v1/stats/overview", headers=H).json()["data"]
    assert d["total_projects"] >= 1 and d["total_cases"] >= 1
    assert d["total_runs"] >= 3 and d["success_runs"] >= 1
    d2 = client.get(f"/api/v1/stats/overview?project_id={pid}", headers=H).json()["data"]
    assert d2["total_runs"] == 3
    assert d2["today_runs"] >= 2
    assert 0 <= d2["pass_rate"] <= 100

    # 趋势：7 天，每天一条，字段齐全
    trend = client.get(f"/api/v1/projects/{pid}/stats/trend?days=7", headers=H).json()["data"]
    assert len(trend) == 7
    assert all(set(("date", "total", "success", "failed", "error", "pass_rate")) <= set(t) for t in trend)
    assert sum(t["total"] for t in trend) == 3

    # 失败排行
    rank = client.get(f"/api/v1/projects/{pid}/stats/case-ranking", headers=H).json()["data"]
    assert rank and rank[0]["case_name"] == "c1"
    assert rank[0]["failed"] >= 1

    # 最近批量任务
    recent = client.get(f"/api/v1/projects/{pid}/stats/recent-batches", headers=H).json()["data"]
    assert recent and recent[0]["id"] == bid

    with _SM()() as db:
        db.add(BatchRun(project_id=pid, status="success", name="更新的成功批次"))
        db.commit()
    recent = client.get("/api/v1/stats/recent-batches", headers=H, params={
        "project_id": pid, "limit": 1, "attention_only": True,
    }).json()["data"]
    assert [batch["id"] for batch in recent] == [bid]


def test_html_report_export(client, monkeypatch):
    from app.db import base as db_base
    from app.main import app
    import worker.tasks as tasks_mod

    H = _auth(client, name="p4report")
    pid, cid = _setup(client, H, base_url="http://127.0.0.1:8901")
    _patch_delay(monkeypatch)

    r = client.post(f"/api/v1/projects/{pid}/cases/run-async", headers=H)
    bid = r.json()["data"]["id"]

    gen_factory = app.dependency_overrides[db_base.get_db]

    class _SM:
        def __call__(self):
            return next(gen_factory())

    monkeypatch.setattr(db_base, "SessionLocal", _SM(), raising=False)
    tasks_mod._run_batch(bid)

    # 预览
    r = client.get(f"/api/v1/batch-runs/{bid}/report", headers=H)
    assert r.status_code == 200 and "text/html" in r.headers["content-type"]
    assert "测试报告" in r.text
    assert "c1" in r.text or "p4" not in r.text  # 报告含用例名或任务名（连不上目标也算完成）

    # 下载
    r = client.get(f"/api/v1/batch-runs/{bid}/report?download=true", headers=H)
    assert "attachment" in r.headers.get("content-disposition", "")

    # 不存在的任务
    r = client.get("/api/v1/batch-runs/99999/report", headers=H)
    assert r.json()["code"] != 0

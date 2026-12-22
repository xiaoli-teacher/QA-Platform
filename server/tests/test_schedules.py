"""P3-C 集成测试：定时回归（计划 CRUD + 调度触发 + 状态筛选修复回归）。

不依赖真实 Worker 线程：直接调用 fire_due()，用测试内存库 + monkeypatch delay。
"""
from .conftest import register_and_login
import uuid
from datetime import datetime, timedelta

import pytest
from croniter import croniter


def _auth(client, name=None):
    name = name or ("sch" + uuid.uuid4().hex[:6])
    register_and_login(client, json={"username": name, "password": "test123"})
    r = client.post("/api/v1/auth/login", json={"username": name, "password": "test123"})
    return {"Authorization": f"Bearer {r.json()['data']['access_token']}"}


def _setup(client, H):
    pid = client.post("/api/v1/projects", json={"name": "sch-proj", "base_url": "http://127.0.0.1:9"},
                      headers=H).json()["data"]["id"]
    client.post(f"/api/v1/projects/{pid}/cases", headers=H, json={
        "name": "c1", "method": "GET", "url": "/x", "sort": 0, "timeout_s": 1})
    return pid


def _patch_delay(monkeypatch):
    fired = []

    def _fake_delay(batch_id):
        fired.append(batch_id)

        class _R:
            id = f"fake-{batch_id}"

        return _R()

    monkeypatch.setattr("worker.tasks.execute_batch.delay", _fake_delay)
    return fired


def _session_factory(client):
    """复用 conftest 的 get_db override，把测试库会话包装成 sessionmaker。"""
    from app.main import app

    gen_factory = app.dependency_overrides[app_db_base.get_db]

    class _SM:
        def __call__(self):
            return next(gen_factory())

    return _SM()


from app.db import base as app_db_base  # noqa: E402


def test_schedule_crud_and_validation(client):
    H = _auth(client)
    pid = _setup(client, H)

    # cron 合法性校验
    r = client.post(f"/api/v1/projects/{pid}/schedules", headers=H,
                    json={"name": "每天回归", "cron": "30 2 * * *"})
    assert r.json()["code"] == 0
    sid = r.json()["data"]["id"]

    r = client.post(f"/api/v1/projects/{pid}/schedules", headers=H,
                    json={"name": "bad", "cron": "not-a-cron"})
    assert r.json()["code"] != 0

    # 列表
    rows = client.get(f"/api/v1/projects/{pid}/schedules", headers=H).json()["data"]
    assert len(rows) == 1 and rows[0]["cron"] == "30 2 * * *"

    # 更新
    r = client.put(f"/api/v1/schedules/{sid}", headers=H,
                   json={"name": "每天回归", "cron": "0 3 * * *", "enabled": False, "description": "改成3点"})
    assert r.json()["data"]["cron"] == "0 3 * * *"
    assert r.json()["data"]["enabled"] is False

    # 删除
    r = client.delete(f"/api/v1/schedules/{sid}", headers=H)
    assert r.json()["code"] == 0
    rows = client.get(f"/api/v1/projects/{pid}/schedules", headers=H).json()["data"]
    assert rows == []


def test_scheduler_fires_due_schedules(client, monkeypatch):
    from worker.scheduler import fire_due

    H = _auth(client)
    pid = _setup(client, H)
    fired = _patch_delay(monkeypatch)
    SM = _session_factory(client)

    # 创建计划
    r = client.post(f"/api/v1/projects/{pid}/schedules", headers=H,
                    json={"name": "定时回归", "cron": "* * * * *", "enabled": True})  # 每分钟
    sid = r.json()["data"]["id"]

    from app.models.task_schedule import TaskSchedule

    db = SM()
    s = db.get(TaskSchedule, sid)
    assert s.next_fire_at  # 创建后首轮调度已算出下次时间
    db.close()

    # 首扫不触发（只计算 next_fire_at）
    db = SM()
    assert fire_due(SM) == 0
    db.close()

    # 把 next_fire_at 拨到过去 -> 触发
    db = SM()
    s = db.get(TaskSchedule, sid)
    s.next_fire_at = datetime.now() - timedelta(seconds=10)
    db.commit()
    db.close()

    n = fire_due(SM)
    assert n == 1
    assert len(fired) == 1

    db = SM()
    s = db.get(TaskSchedule, sid)
    assert s.last_run_id == fired[0]
    assert s.next_fire_at > datetime.now()  # 已重算下次时间
    db.close()

    # 产生的 batch_run：scheduled 触发
    d = client.get(f"/api/v1/batch-runs/{fired[0]}", headers=H).json()["data"]
    assert d["trigger"] == "scheduled"
    assert d["name"].endswith("定时回归")

    # 已停用的计划不触发
    client.put(f"/api/v1/schedules/{sid}", headers=H,
               json={"name": "定时回归", "cron": "* * * * *", "enabled": False})
    db = SM()
    s = db.get(TaskSchedule, sid)
    s.next_fire_at = datetime.now() - timedelta(seconds=10)
    db.commit()
    db.close()
    assert fire_due(SM) == 0
    assert len(fired) == 1


def test_batch_runs_status_filter(client, monkeypatch):
    """回归测试：页签筛选 status 参数后端必须生效。"""
    H = _auth(client)
    pid = _setup(client, H)
    fired = _patch_delay(monkeypatch)

    client.post(f"/api/v1/projects/{pid}/cases/run-async", headers=H)
    from worker.scheduler import fire_due
    fire_due(_session_factory(client))

    r = client.get(f"/api/v1/projects/{pid}/batch-runs?status=pending", headers=H).json()["data"]
    assert all(i["status"] == "pending" for i in r["items"]) and r["total"] >= 1
    r = client.get(f"/api/v1/projects/{pid}/batch-runs?status=success", headers=H).json()["data"]
    assert r["total"] == 0


def test_compute_next():
    from worker.scheduler import compute_next

    base = datetime(2026, 1, 1, 0, 0, 0)
    nxt = compute_next("30 2 * * *", base)
    assert (nxt.hour, nxt.minute) == (2, 30)

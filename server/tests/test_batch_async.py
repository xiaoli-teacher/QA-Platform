"""P3-B 集成测试：批量执行异步化（BatchRun 状态流转 + Worker 任务）。

不依赖 Redis/Worker 进程：
- API 层：提交 run-async 时 monkeypatch 掉 delay()，只验证建单/校验逻辑
- Worker 层：直接调用 worker.tasks._run_batch()，验证逐条执行、进度更新、
  run_records 落库与状态流转
"""
from .conftest import register_and_login
import pytest


class _FakeAsyncResult:
    id = "fake-task-id-123"


def _auth(client, name="p3btester"):
    register_and_login(client, json={"username": name, "password": "test123"})
    r = client.post("/api/v1/auth/login", json={"username": name, "password": "test123"})
    return {"Authorization": f"Bearer {r.json()['data']['access_token']}"}


def _patch_session_to_test_db(client, monkeypatch):
    """把 worker 任务用的 SessionLocal 指到 conftest 的测试内存库。

    conftest 把 app.db.base.get_db override 成了基于 TestingSession 的生成器，
    这里复用同一个生成器，包一层 close() 让连接归还测试库。
    """
    from app.db import base as db_base
    from app.main import app

    gen_factory = app.dependency_overrides[db_base.get_db]

    class _SM:
        def __call__(self):
            gen = gen_factory()
            # 直接返回同一个 session，不包装 close：
            # 任务执行完自己会 close，内存库随测试进程销毁，无需 gen.close()
            return next(gen)

    monkeypatch.setattr(db_base, "SessionLocal", _SM(), raising=False)


def test_run_async_api_and_worker(client, monkeypatch):
    import worker.tasks as tasks_mod

    H = _auth(client)
    pid = client.post("/api/v1/projects", json={"name": "p3b", "base_url": "http://127.0.0.1:9"},
                      headers=H).json()["data"]["id"]

    # 两条启用用例：连不上目标会 error，但足以验证状态流转与计数
    client.post(f"/api/v1/projects/{pid}/cases", headers=H, json={
        "name": "c1", "method": "GET", "url": "/x", "sort": 0, "timeout_s": 1})
    client.post(f"/api/v1/projects/{pid}/cases", headers=H, json={
        "name": "c2", "method": "GET", "url": "/y", "sort": 1, "timeout_s": 1})
    client.post(f"/api/v1/projects/{pid}/cases", headers=H, json={
        "name": "disabled", "method": "GET", "url": "/z", "sort": 2, "enabled": False})

    # 空项目不能提交
    pid_empty = client.post("/api/v1/projects", json={"name": "p3b-empty"},
                            headers=H).json()["data"]["id"]
    r = client.post(f"/api/v1/projects/{pid_empty}/cases/run-async", headers=H)
    assert r.json()["code"] != 0

    # monkeypatch 掉 celery delay，不依赖 Redis
    monkeypatch.setattr("worker.tasks.execute_batch.delay",
                        lambda run_id: _FakeAsyncResult())
    r = client.post(f"/api/v1/projects/{pid}/cases/run-async", headers=H)
    assert r.json()["code"] == 0
    run = r.json()["data"]
    assert run["status"] == "pending"
    assert run["total"] == 2  # 只统计启用用例
    assert run["celery_task_id"] == "fake-task-id-123"

    # 轮询接口
    r = client.get(f"/api/v1/batch-runs/{run['id']}", headers=H)
    assert r.json()["data"]["status"] == "pending"

    # 直接调用 worker 同步实现（等价于 Worker 进程执行该任务）
    _patch_session_to_test_db(client, monkeypatch)
    out = tasks_mod._run_batch(run["id"])
    assert out["ok"] is True

    d = client.get(f"/api/v1/batch-runs/{run['id']}/detail", headers=H).json()["data"]
    assert d["status"] == "failed"  # 全部 error -> failed（存在失败）
    assert d["done"] == 2 and d["total"] == 2
    assert d["error"] == 2 and d["success"] == 0
    assert d["finished_at"]
    assert len(d["results"]) == 2
    assert d["results"][0]["case_name"] == "c1"

    # 每条用例都落了 run_records
    records = client.get(f"/api/v1/projects/{pid}/records", headers=H).json()["data"]
    assert records["total"] == 2
    saved = client.get(f"/api/v1/records/{records['items'][0]['id']}", headers=H).json()["data"]
    assert saved["error_kind"] and saved["error_kind"] == d["results"][-1]["error_kind"]

    # 任务列表接口
    r = client.get(f"/api/v1/projects/{pid}/batch-runs", headers=H)
    assert r.json()["data"]["total"] == 1

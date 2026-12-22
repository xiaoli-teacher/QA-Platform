"""P7 单元测试模块测试：真实跑 pytest 引擎 + CRUD + 历史。"""
from .conftest import register_and_login
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

from app.models.project import Project


def _token(client, username="unituser"):
    r = register_and_login(client, json={"username": username, "password": "test123"})
    if r.status_code not in (200, 201):
        r = client.post("/api/v1/auth/login", json={"username": username, "password": "test123"})
    return r.json()["data"]["access_token"]


def _new_project(client, h):
    from app.db.base import get_db
    dbs = next(client.app.dependency_overrides[get_db]())
    p = Project(name="单元测试项目", base_url="http://x")
    dbs.add(p)
    dbs.commit()
    dbs.refresh(p)
    pid = p.id
    dbs.close()
    return pid


def test_pytest_runner_cases():
    """执行引擎：全通过 / 有失败 / 空代码 三种。"""
    from app.services.pytest_runner import run_pytest

    ok = run_pytest("def test_ok():\n    assert 1 + 1 == 2\n")
    assert ok["status"] == "success"
    assert ok["passed"] == 1 and ok["failed"] == 0 and ok["total"] == 1

    bad = run_pytest("def test_bad():\n    assert 1 == 2\n")
    assert bad["status"] == "failed"
    assert bad["failed"] == 1 and bad["total"] == 1
    assert "assert" in bad["output"]

    empty = run_pytest("   ")
    assert empty["status"] == "error"
    assert empty["message"]


def test_pytest_runner_timeout():
    from app.services.pytest_runner import run_pytest

    r = run_pytest("import time\ndef test_slow():\n    time.sleep(10)\n    assert True\n", timeout=1)
    assert r["status"] == "error"
    assert "超时" in r["message"]


def test_unit_test_crud_run_history(client):
    token = _token(client)
    h = {"Authorization": f"Bearer {token}"}
    pid = _new_project(client, h)

    # 创建
    r = client.post(f"/api/v1/projects/{pid}/unit-tests", json={
        "name": "加法测试", "code": "def test_add():\n    assert 2 + 3 == 5\n", "description": "示例",
    }, headers=h)
    assert r.json()["code"] == 0, r.json()
    cid = r.json()["data"]["id"]
    assert r.json()["data"]["code"].startswith("def test_add")

    # 详情 / 列表 / 更新
    d = client.get(f"/api/v1/unit-tests/{cid}", headers=h).json()["data"]
    assert d["name"] == "加法测试"
    assert len(client.get(f"/api/v1/projects/{pid}/unit-tests", headers=h).json()["data"]) == 1
    r = client.put(f"/api/v1/unit-tests/{cid}", json={
        "name": "加法测试2", "code": d["code"], "description": "改过",
    }, headers=h)
    assert r.json()["code"] == 0

    # 执行
    r = client.post(f"/api/v1/unit-tests/{cid}/run", headers=h)
    assert r.json()["code"] == 0, r.json()
    result = r.json()["data"]["result"]
    assert result["status"] == "success" and result["passed"] == 1

    # 历史
    runs = client.get(f"/api/v1/unit-tests/{cid}/runs", headers=h).json()["data"]
    assert len(runs) == 1 and runs[0]["status"] == "success"
    run_detail = client.get(f"/api/v1/unit-test-runs/{runs[0]['id']}", headers=h).json()["data"]
    assert run_detail["passed"] == 1 and run_detail["output"].strip()

    # debug 试跑不落库
    r = client.post("/api/v1/unit-tests/debug", json={
        "code": "def test_x():\n    assert True\n",
    }, headers=h)
    assert r.json()["code"] == 0 and r.json()["data"]["status"] == "success", r.json()

    # 删除
    r = client.delete(f"/api/v1/unit-tests/{cid}", headers=h)
    assert r.json()["code"] == 0
    assert client.get(f"/api/v1/unit-tests/{cid}", headers=h).json()["code"] != 0

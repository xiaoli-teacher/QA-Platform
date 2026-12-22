"""P3-A 集成测试：环境变量 + 变量提取 + 批量链路传递。

本地被测服务提供 /login（返回 token）和 /whoami（校验 X-Token），
完整模拟"登录取 token -> 带 token 调业务接口"的链路场景。
"""
from .conftest import register_and_login
import threading
import time

import pytest
import uvicorn
from fastapi import FastAPI, Header, HTTPException
from pydantic import BaseModel


class LoginBody(BaseModel):
    username: str = ""
    password: str = ""


@pytest.fixture(scope="module")
def target():
    app = FastAPI()

    @app.post("/login")
    def login(body: LoginBody):
        if body.username != "tester" or body.password != "pass123":
            raise HTTPException(401, "bad credentials")
        return {"token": "tok-abc-123", "user": body.username, "session.data": {"凭据": "tok-abc-123"}}

    @app.get("/whoami")
    def whoami(x_token: str = Header(default="")):
        if x_token != "tok-abc-123":
            raise HTTPException(401, "missing token")
        return {"user": "tester", "source": "whoami"}

    @app.get("/health")
    def health():
        return {"status": "ok"}

    server = uvicorn.Server(uvicorn.Config(app, host="127.0.0.1", port=0, log_level="error"))
    t = threading.Thread(target=server.run, daemon=True)
    t.start()
    for _ in range(100):
        if server.started:
            break
        time.sleep(0.05)
    port = server.servers[0].sockets[0].getsockname()[1]
    yield f"http://127.0.0.1:{port}"
    server.should_exit = True
    t.join(timeout=3)


def _auth(client):
    register_and_login(client, json={"username": "p3tester", "password": "test123"})
    r = client.post("/api/v1/auth/login", json={"username": "p3tester", "password": "test123"})
    return {"Authorization": f"Bearer {r.json()['data']['access_token']}"}


def test_env_var_crud_and_scope(client, target):
    H = _auth(client)
    pid = client.post("/api/v1/projects", json={"name": "p3", "base_url": target},
                      headers=H).json()["data"]["id"]

    # 全局 + 项目私有，同名项目覆盖全局
    client.post("/api/v1/env-vars", json={"name": "test_user", "value": "tester"}, headers=H)
    client.post("/api/v1/env-vars", json={"name": "test_user", "value": "tester", "project_id": pid}, headers=H)
    client.post("/api/v1/env-vars", json={"name": "test_password", "value": "pass123", "project_id": pid}, headers=H)

    rows = client.get(f"/api/v1/env-vars?project_id={pid}", headers=H).json()["data"]
    merged = {r["name"]: r["value"] for r in rows}
    assert merged["test_user"] == "tester" and merged["test_password"] == "pass123"

    # 重名冲突
    r = client.post("/api/v1/env-vars", json={"name": "test_user", "value": "x"}, headers=H)
    assert r.json()["code"] != 0

    # 更新/删除
    vid = next(r["id"] for r in rows if r["scope"] == "项目" and r["name"] == "test_password")
    r = client.put(f"/api/v1/env-vars/{vid}", json={"name": "test_password", "value": "changed"}, headers=H)
    assert r.json()["data"]["value"] == "changed"
    client.delete(f"/api/v1/env-vars/{vid}", headers=H)
    rows = client.get(f"/api/v1/env-vars?project_id={pid}", headers=H).json()["data"]
    assert not any(r["name"] == "test_password" and r["scope"] == "项目" for r in rows)


def test_extract_and_chain(client, target):
    H = _auth(client)
    pid = client.post("/api/v1/projects", json={"name": "p3chain", "base_url": target},
                      headers=H).json()["data"]["id"]
    client.post("/api/v1/env-vars", json={"name": "test_user", "value": "tester", "project_id": pid}, headers=H)
    client.post("/api/v1/env-vars", json={"name": "test_password", "value": "pass123", "project_id": pid}, headers=H)

    # sort=0：登录，提取 $.token -> auth_token
    r = client.post(f"/api/v1/projects/{pid}/cases", headers=H, json={
        "name": "登录取token", "method": "POST", "url": "/login", "sort": 0,
        "body_type": "json",
        "body": '{"username":"{{test_user}}","password":"{{test_password}}"}',
        "assertions": [
            {"type": "status_code", "op": "eq", "value": 200},
            {"type": "extract", "name": "auth_token", "source": "json", "path": "$.token", "desc": "提取 token"},
            {"type": "extract", "name": "session_token", "source": "json",
             "path": '$["session.data"]["凭据"]', "desc": "提取变量 session_token"},
        ],
    })
    assert r.json()["code"] == 0

    # sort=1：带前一条提取的 token
    r = client.post(f"/api/v1/projects/{pid}/cases", headers=H, json={
        "name": "带token查身份", "method": "GET", "url": "/whoami", "sort": 1,
        "headers": {"X-Token": "{{session_token}}"},
        "assertions": [
            {"type": "status_code", "op": "eq", "value": 200},
            {"type": "json", "path": "$.user", "op": "eq", "value": "tester"},
        ],
    })
    assert r.json()["code"] == 0
    # 未启用的干扰用例
    client.post(f"/api/v1/projects/{pid}/cases", headers=H, json={
        "name": "禁用用例", "method": "GET", "url": "/health", "sort": 2, "enabled": False,
    })

    # 单条执行：环境变量渲染 + 提取结果
    all_cases = client.get(f"/api/v1/projects/{pid}/cases", headers=H).json()["data"]
    login_cid = next(c["id"] for c in all_cases if c["name"] == "登录取token")
    d = client.post(f"/api/v1/cases/{login_cid}/run", headers=H).json()["data"]
    assert d["status"] == "success", d["assertions"]
    assert d["extracted"]["auth_token"] == "tok-abc-123"
    assert d["extracted"]["session_token"] == "tok-abc-123"
    assert '"username":"tester"' in d["request"]["body"].replace(" ", "")

    # 批量执行：链路传递
    d = client.post(f"/api/v1/projects/{pid}/cases/run-all", headers=H).json()["data"]
    assert d["summary"]["total"] == 2
    assert d["summary"]["success"] == 2, [r["assertions"] for r in d["results"]]
    assert d["results"][0]["extracted"]["auth_token"] == "tok-abc-123"
    # 第二条请求头里是真实 token，不是模板
    assert d["results"][1]["request"]["headers"]["X-Token"] == "tok-abc-123"

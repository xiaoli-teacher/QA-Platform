"""用例/执行接口集成测试：注册登录 -> 建项目 -> 建用例 -> 执行 -> 记录。

被测服务由夹具在本机随机端口起一个真实 uvicorn（/health 接口），
全程不依赖外网、不依赖开发服务器是否在跑。
"""
from .conftest import register_and_login
import threading
import time

import pytest
import uvicorn
from fastapi import FastAPI, Request


@pytest.fixture(scope="module")
def target():
    """本地被测服务，返回 base_url。"""
    app = FastAPI()

    @app.get("/health")
    def health():
        return {"status": "ok"}

    @app.api_route("/echo", methods=["GET", "POST"])
    async def echo(request: Request):
        return {"query": request.query_params.multi_items(), "body": (await request.body()).decode()}

    @app.get("/response-fields")
    def response_fields():
        return {"meta.data": {"有效": False, "archived_at": None}, "items": [{"total": 0}]}

    @app.get("/json-null")
    def json_null():
        return None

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


def _auth_headers(client):
    register_and_login(client, json={"username": "tester2", "password": "test123"})
    r = client.post("/api/v1/auth/login", json={"username": "tester2", "password": "test123"})
    token = r.json()["data"]["access_token"]
    return {"Authorization": f"Bearer {token}"}


def test_project_crud(client):
    H = _auth_headers(client)
    # 创建
    r = client.post("/api/v1/projects", json={"name": "演示项目", "base_url": "http://127.0.0.1"},
                    headers=H)
    assert r.json()["code"] == 0
    pid = r.json()["data"]["id"]
    # 重名
    r = client.post("/api/v1/projects", json={"name": "演示项目"}, headers=H)
    assert r.json()["code"] != 0
    # 列表带用例数
    r = client.get("/api/v1/projects", headers=H)
    assert r.json()["data"][0]["case_count"] == 0
    # 更新
    r = client.put(f"/api/v1/projects/{pid}", json={"base_url": "http://127.0.0.1:9999"}, headers=H)
    assert r.json()["data"]["base_url"] == "http://127.0.0.1:9999"
    # 删除
    r = client.delete(f"/api/v1/projects/{pid}", headers=H)
    assert r.json()["code"] == 0
    r = client.get("/api/v1/projects", headers=H)
    assert r.json()["data"] == []


def test_duplicate_case_creates_an_independent_disabled_copy(client):
    headers = _auth_headers(client)
    project = client.post("/api/v1/projects", json={"name": "用例复制"}, headers=headers).json()["data"]
    original = client.post(f"/api/v1/projects/{project['id']}/cases", headers=headers, json={
        "name": "场景" * 64, "method": "POST", "url": "/items", "sort": 4,
        "params": {"page": "1"}, "headers": {"X-Key": "{{test_key}}"},
        "body_type": "json", "body": '{"count":1}',
        "assertions": [{"type": "json", "path": "$.data.id", "op": "exists"}],
    }).json()["data"]
    path = f"/api/v1/cases/{original['id']}/duplicate"
    assert client.post(path).status_code == 401
    copied = client.post(path, headers=headers).json()["data"]
    assert copied["id"] != original["id"] and copied["project_id"] == original["project_id"]
    assert copied["enabled"] is False and len(copied["name"]) == 128 and copied["name"].endswith("副本")
    for key in ("method", "url", "sort", "params", "headers", "body_type", "body", "assertions"):
        assert copied[key] == original[key]
    client.put(f"/api/v1/cases/{copied['id']}", headers=headers, json={"params": {"page": "99"}})
    assert client.get(f"/api/v1/cases/{original['id']}", headers=headers).json()["data"] == original
    assert client.get(f"/api/v1/projects/{project['id']}/records", headers=headers).json()["data"]["total"] == 0


def test_case_run_full_flow(client, target):
    H = _auth_headers(client)
    pid = client.post("/api/v1/projects", json={"name": "p", "base_url": target},
                      headers=H).json()["data"]["id"]

    # 用例 URL 只写路径，执行时拼项目的 base_url
    r = client.post(f"/api/v1/projects/{pid}/cases", headers=H, json={
        "name": "健康检查", "method": "GET", "url": "/health",
        "assertions": [
            {"type": "status_code", "op": "eq", "value": 200},
            {"type": "json", "path": "$.status", "op": "eq", "value": "ok"},
        ],
    })
    cid = r.json()["data"]["id"]

    # 执行
    r = client.post(f"/api/v1/cases/{cid}/run", headers=H)
    data = r.json()["data"]
    assert data["record_id"] > 0
    assert data["status"] == "success", data["assertions"]
    assert data["status_code"] == 200
    assert all(a["passed"] for a in data["assertions"])
    assert data["request"]["url"] == f"{target}/health"

    # 执行记录
    r = client.get(f"/api/v1/projects/{pid}/records", headers=H)
    assert r.json()["data"]["total"] == 1
    rid = r.json()["data"]["items"][0]["id"]
    detail = client.get(f"/api/v1/records/{rid}", headers=H).json()["data"]
    assert detail["request"]["method"] == "GET"
    assert "assertions" in detail

    # 试跑（不落库）：断言失败场景
    r = client.post("/api/v1/cases/debug", headers=H, json={
        "method": "GET", "url": f"{target}/health",
        "assertions": [{"type": "status_code", "op": "eq", "value": 404}],
    })
    d = r.json()["data"]
    assert d["status"] == "failed"
    assert d["assertions"][0]["passed"] is False

    # 批量执行
    r = client.post(f"/api/v1/projects/{pid}/cases/run-all", headers=H)
    assert r.json()["data"]["summary"]["total"] >= 1


def test_case_variable_render(client, target):
    H = _auth_headers(client)
    r = client.post("/api/v1/cases/debug", headers=H, json={
        "method": "GET", "url": f"{target}/health",
        "headers": {"X-Trace": "{{uuid}}-{{random_int}}"},
        "assertions": [{"type": "status_code", "op": "eq", "value": 200}],
    })
    d = r.json()["data"]
    assert d["status"] == "success"
    # 内置变量已被渲染成非模板文本
    assert "{{" not in d["request"]["headers"]["X-Trace"]


def test_case_invalid_json_body(client, target):
    H = _auth_headers(client)
    r = client.post("/api/v1/cases/debug", headers=H, json={
        "method": "POST", "url": f"{target}/health", "body_type": "json",
        "body": "{bad json",
    })
    d = r.json()["data"]
    assert d["status"] == "error"
    assert "JSON" in d["error_message"]


def test_debug_preserves_url_queries_and_raw_request_body(client, target):
    headers = _auth_headers(client)
    path = "/api/v1/cases/debug"
    request = {"url": f"{target}/echo?tag=a&order=latest&tag=b"}
    response = client.post(path, headers=headers, json=request).json()["data"]["response"]["json"]
    assert response["query"] == [["tag", "a"], ["order", "latest"], ["tag", "b"]]

    merged = client.post(path, headers=headers, json={
        **request, "method": "POST", "params": {"order": "oldest", "limit": 5}, "body_type": "raw", "body": " \n ",
    }).json()["data"]["response"]["json"]
    assert [value for key, value in merged["query"] if key == "tag"] == ["a", "b"]
    assert [value for key, value in merged["query"] if key == "order"] == ["oldest"]
    assert ["limit", "5"] in merged["query"]
    assert merged["body"] == " \n "


def test_response_derived_assertions_round_trip_through_case_execution(client, target):
    headers = _auth_headers(client)
    projects = "/api/v1/projects"
    project = client.post(projects, headers=headers, json={"name": "接口断言", "base_url": target}).json()["data"]
    path = "/response-fields"
    observed = client.post("/api/v1/cases/debug", headers=headers, json={
        "project_id": project["id"], "url": path,
    }).json()["data"]
    assert observed["response"]["json_available"] is True
    assert observed["response"]["json"]["meta.data"]["有效"] is False

    assertions = [
        {"type": "status_code", "op": "eq", "value": 200},
        {"type": "header", "path": "content-type", "op": "eq", "value": "application/json"},
        {"type": "json", "path": '$["meta.data"]["有效"]', "op": "eq", "value": False},
        {"type": "json", "path": '$["meta.data"].archived_at', "op": "eq", "value": None},
        {"type": "json", "path": "$.items[0].total", "op": "eq", "value": 0},
        {"type": "json", "path": "$.items", "op": "exists", "value": None},
    ]
    saved = client.post(f"{projects}/{project['id']}/cases", headers=headers, json={
        "name": "核对接口响应", "url": path, "assertions": assertions,
    }).json()["data"]
    assert saved["assertions"][2]["value"] is False and saved["assertions"][3]["value"] is None
    result = client.post(f"/api/v1/cases/{saved['id']}/run", headers=headers).json()["data"]
    assert result["status"] == "success"
    assert all(assertion["passed"] for assertion in result["assertions"])

    null_result = client.post("/api/v1/cases/debug", headers=headers, json={
        "url": f"{target}/json-null", "assertions": [{"type": "json", "path": "$", "op": "eq", "value": None}],
    }).json()["data"]
    assert null_result["status"] == "success"
    assert null_result["response"]["json"] is None and null_result["response"]["json_available"] is True


def test_selective_enable_disable_is_project_scoped(client):
    headers = _auth_headers(client)
    projects_url = "/api/v1/projects"
    project = client.post(projects_url, json={"name": "博客"}, headers=headers).json()["data"]
    other_project = client.post(projects_url, json={"name": "其他项目"}, headers=headers).json()["data"]
    cases_url = f"{projects_url}/{project['id']}/cases"
    other_cases_url = f"{projects_url}/{other_project['id']}/cases"
    enabled_url = f"{cases_url}/enabled"

    def create(url, name, path, enabled=False):
        response = client.post(url, headers=headers, json={"name": name, "url": path, "enabled": enabled})
        return response.json()["data"]["id"]

    approved = create(cases_url, "文章列表", "/posts")
    pending = create(cases_url, "创建文章", "/posts/new")
    active = create(cases_url, "分类", "/categories", enabled=True)
    foreign = create(other_cases_url, "测试文章", "/posts")

    matching = client.get(cases_url, params={"keyword": "/posts"}, headers=headers).json()["data"]
    assert {case["id"] for case in matching} == {approved, pending}
    matching = client.get(cases_url, params={"keyword": "%"}, headers=headers).json()["data"]
    assert matching == []

    for invalid_id in (foreign, foreign + 100):
        response = client.patch(enabled_url, headers=headers, json={"case_ids": [approved, invalid_id], "enabled": True})
        assert response.status_code == 409
    current = client.get(cases_url, headers=headers).json()["data"]
    assert {c["id"] for c in current if c["enabled"]} == {active}

    payload = {"case_ids": [approved, active, approved], "enabled": True}
    assert client.patch(enabled_url, json=payload).status_code == 401
    response = client.patch(enabled_url, headers=headers, json=payload)
    assert response.json()["data"] == {"changed": 1, "unchanged": 1}
    response = client.patch(enabled_url, headers=headers, json=payload)
    assert response.json()["data"] == {"changed": 0, "unchanged": 2}
    response = client.patch(enabled_url, headers=headers, json={"case_ids": [active], "enabled": False})
    assert response.json()["data"] == {"changed": 1, "unchanged": 0}

    current = client.get(cases_url, headers=headers).json()["data"]
    assert {c["id"] for c in current if c["enabled"]} == {approved}
    assert client.get(other_cases_url, headers=headers).json()["data"][0]["enabled"] is False
    for invalid_payload in ({"case_ids": [], "enabled": False}, {"case_ids": [approved] * 501, "enabled": False}):
        assert client.patch(enabled_url, headers=headers, json=invalid_payload).status_code == 422

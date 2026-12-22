"""执行前检查只读分析用例配置，识别变量链路和格式问题。"""
from .conftest import register_and_login
import json


def prepare(client):
    auth = register_and_login(client, json={
        "username": "preflight_user", "password": "test123",
    }).json()["data"]
    headers = {"Authorization": f"Bearer {auth['access_token']}"}
    project = client.post("/api/v1/projects", headers=headers, json={
        "name": "接口测试项目", "base_url": "http://127.0.0.1:9",
    }).json()["data"]
    prefix = f"/api/v1/projects/{project['id']}"
    return headers, project["id"], prefix


def test_preflight_detects_variable_order_without_dispatching_or_exposing_values(client, monkeypatch):
    headers, pid, project = prepare(client)
    def unexpected_call(*args, **kwargs):
        raise AssertionError("检查过程中不能执行或派发请求")
    monkeypatch.setattr("worker.tasks.execute_batch.delay", unexpected_call)
    monkeypatch.setattr("httpx.HTTPTransport.handle_request", unexpected_call)
    for scope, value in [(0, "global"), (pid, "{{session_token}}")]:
        response = client.post("/api/v1/env-vars", headers=headers, json={
            "project_id": scope, "name": "token_alias", "value": value,
        })
        assert response.status_code == 200
    environment = client.post(f"{project}/environments", headers=headers, json={
        "name": "测试环境", "base_url": "http://127.0.0.1:9/testing",
        "variables": {"test_key": "stored-secret-value"},
    }).json()["data"]
    cases = []
    for payload in [
        {"name": "获取会话", "url": "/session", "headers": {"X-Key": "{{test_key}}"},
         "assertions": [{"type": "EXTRACT", "source": "JSON", "name": "session_token", "path": "$.token"}]},
        {"name": "查询资源", "url": "/items", "headers": {"X-Token": "{{token_alias}}"},
         "assertions": [{"type": "status_code", "value": 200}]},
    ]:
        cases.append(client.post(f"{project}/cases", headers=headers, json=payload).json()["data"])
    check_url = f"{project}/cases/preflight"
    params = {"environment_id": environment["id"]}
    wrong_order = client.post(check_url, params=params, headers=headers,
                              json={"case_ids": [cases[1]["id"], cases[0]["id"]]}).json()["data"]
    assert wrong_order["issue_count"] == 1
    assert "第 2 步" in wrong_order["steps"][0]["issues"][0]

    response = client.post(check_url, params=params, headers=headers,
                           json={"case_ids": [case["id"] for case in cases]})
    checked = response.json()["data"]
    assert checked["environment"]["id"] == environment["id"]
    assert checked["issue_count"] == 0 and checked["dependency_count"] == 1
    assert checked["steps"][1]["dependencies"] == [{"variable": "session_token", "position": 1}]
    assert "stored-secret-value" not in response.text
    assert client.get(f"{project}/records", headers=headers).json()["data"]["total"] == 0
    assert client.get(f"{project}/batch-runs", headers=headers).json()["data"]["total"] == 0


def test_preflight_checks_saved_request_and_assertion_formats(client):
    headers, _, project = prepare(client)
    case = client.post(f"{project}/cases", headers=headers, json={
        "name": "配置待完善", "url": "ftp://invalid.example/path", "body_type": "json", "body": "{invalid",
        "headers": {"X-Required": "{{missing_key}}"},
        "assertions": [{"type": "json", "path": "$.items[*].id"}, {"type": "extract", "name": ""}],
    }).json()["data"]
    check_url = f"{project}/cases/preflight"
    response = client.post(check_url, headers=headers).json()["data"]
    issues = json.dumps(response["steps"][0]["issues"], ensure_ascii=False)
    assert "missing_key" in issues and "JSON" in issues and "路径格式" in issues and "缺少名称" in issues

    client.put(f"/api/v1/cases/{case['id']}", headers=headers, json={"enabled": False})
    selected = {"case_ids": [case["id"]]}
    assert client.post(check_url, headers=headers, json=selected).status_code == 400
    assert client.post(check_url, json=selected).status_code == 401
    assert client.post(check_url, headers=headers, json={"case_ids": []}).status_code == 422

from .conftest import register_and_login
from copy import deepcopy
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
import json
from threading import Thread

import pytest


@pytest.fixture()
def context(client):
    credentials = {"username": "data_tester", "password": "test123"}
    assert register_and_login(client, json=credentials).status_code == 200
    token = client.post("/api/v1/auth/login", json=credentials).json()["data"]["access_token"]
    headers = {"Authorization": f"Bearer {token}"}
    project = client.post("/api/v1/projects", headers=headers, json={"name": "Data-driven API"}).json()["data"]
    base = f"/api/v1/projects/{project['id']}"
    return headers, base


def dataset():
    return {
        "template": {
            "name": "创建条目", "method": "POST", "url": "/items/{{item_id}}",
            "headers": {"X-Token": "{{token}}", "X-Scenario": "case-{{item_id}}"},
            "params": {"query": "{{query}}"}, "body_type": "json",
            "body": json.dumps({"title": "{{title}}", "count": "{{count}}", "active": "{{active}}",
                                "extra": "{{extra}}", "metadata": "{{metadata}}"}),
            "assertions": [{"type": "status_code", "op": "eq", "value": "{{expected_code}}"}],
            "enabled": True, "sort": 99,
        },
        "rows": [
            {"name": "正常参数", "variables": {
                "item_id": 1, "title": '中英文 "标题"\\path\nsecond line', "query": "QA & test",
                "count": 3, "active": False, "extra": None,
                "metadata": {"tags": ["qa", "api"]}, "expected_code": 201,
            }},
            {"name": "负数边界", "variables": {
                "item_id": 2, "title": "", "query": "", "count": -1, "active": True,
                "extra": None, "metadata": {}, "expected_code": 422,
            }},
        ],
    }


def test_preview_is_read_only_and_import_is_repeatable_and_project_scoped(client, context):
    headers, base = context
    endpoint = f"{base}/case-imports/data-driven"
    payload = dataset()
    assert client.post(f"{endpoint}/preview", json=payload).status_code == 401
    response = client.post(f"{endpoint}/preview", headers=headers, json=payload)
    assert response.status_code == 200, response.text
    rows = response.json()["data"]["cases"]
    assert len(rows) == 2 and all(not row["exists"] for row in rows)
    assert rows[0]["remaining_variables"] == ["token"]
    case = rows[0]["case"]
    assert case["url"] == "/items/1" and case["headers"]["X-Scenario"] == "case-1"
    assert case["assertions"][0]["value"] == 201
    assert json.loads(case["body"]) == {key: payload["rows"][0]["variables"][key]
                                       for key in ("title", "count", "active", "extra", "metadata")}
    assert client.get(f"{base}/cases", headers=headers).json()["data"] == []

    selection = {**payload, "selected": [0]}
    assert client.post(endpoint, headers=headers, json=selection).json()["data"] == {"created": 1, "skipped_existing": 0}
    saved, = client.get(f"{base}/cases", headers=headers).json()["data"]
    assert saved["name"] == "创建条目 · 正常参数" and saved["enabled"] is False and saved["sort"] == 0
    assert client.patch(f"{base}/cases/enabled", headers=headers,
                        json={"case_ids": [saved["id"]], "enabled": True}).status_code == 200
    assert client.post(endpoint, headers=headers, json=selection).json()["data"] == {"created": 0, "skipped_existing": 1}

    preview = client.post(f"{endpoint}/preview", headers=headers, json=payload).json()["data"]["cases"]
    assert preview[0]["exists"] and not preview[1]["exists"]
    other = client.post("/api/v1/projects", headers=headers, json={"name": "Another project"}).json()["data"]
    other_url = f"/api/v1/projects/{other['id']}/case-imports/data-driven"
    assert client.post(other_url, headers=headers, json=selection).json()["data"]["created"] == 1


def test_invalid_data_cannot_leave_partially_created_cases(client, context):
    headers, base = context
    endpoint = f"{base}/case-imports/data-driven"
    invalid = dataset()
    del invalid["rows"][1]["variables"]["count"]
    response = client.post(endpoint, headers=headers, json={**invalid, "selected": [0, 1]})
    assert response.status_code == 400 and "第 2 行缺少数据变量 count" in response.json()["message"]
    assert client.get(f"{base}/cases", headers=headers).json()["data"] == []

    duplicate_names = dataset()
    duplicate_names["rows"][1]["name"] = " 正常参数 "
    assert client.post(f"{endpoint}/preview", headers=headers, json=duplicate_names).status_code == 400
    assert client.post(endpoint, headers=headers, json={**dataset(), "selected": [2]}).status_code == 422
    too_many = {**dataset(), "rows": dataset()["rows"] * 51}
    assert client.post(f"{endpoint}/preview", headers=headers, json=too_many).status_code == 422

    bad_json = dataset()
    bad_json["template"]["body"] = '{"count":{{count}}}'
    assert "Body" in client.post(f"{endpoint}/preview", headers=headers, json=bad_json).json()["message"]
    bad_json["template"]["body"] = '{"count":"{{count}}","invalid":NaN}'
    assert client.post(f"{endpoint}/preview", headers=headers, json=bad_json).status_code == 400
    too_long = dataset()
    too_long["template"]["name"] = "a" * 128
    assert client.post(endpoint, headers=headers, json={**too_long, "selected": [0, 1]}).status_code == 400
    assert client.get(f"{base}/cases", headers=headers).json()["data"] == []


def test_substitutions_preserve_literals_and_data_limits(client, context):
    headers, base = context
    endpoint = f"{base}/case-imports/data-driven/preview"
    payload = dataset()
    payload["rows"][0]["variables"]["title"] = "{{item_id}}"
    response = client.post(endpoint, headers=headers, json=payload)
    assert response.status_code == 200, response.text
    assert json.loads(response.json()["data"]["cases"][0]["case"]["body"])["title"] == "{{item_id}}"
    payload["rows"][0]["variables"]["count"] = 9007199254740993
    response = client.post(endpoint, headers=headers, json={**payload, "rows": json.dumps(payload["rows"])})
    assert response.status_code == 200, response.text
    assert json.loads(response.json()["data"]["cases"][0]["case"]["body"])["count"] == 9007199254740993
    oversized = deepcopy(payload)
    oversized["rows"][0]["variables"]["title"] = "测" * (1024 * 1024 // 3)
    response = client.post(endpoint, headers=headers, json=oversized)
    assert response.status_code == 400 and "1 MiB" in response.json()["message"]


def test_generated_cases_run_with_typed_bodies_expected_status_and_environment_variables(client, context):
    headers, base = context
    seen = []

    class Target(BaseHTTPRequestHandler):
        def do_POST(self):
            body = json.loads(self.rfile.read(int(self.headers["Content-Length"])))
            seen.append((self.path, self.headers["X-Token"], body))
            status = 400
            if isinstance(body, dict):
                status = 201 if body["count"] >= 0 else 422
            self.send_response(status)
            self.end_headers()
            self.wfile.write(b"{}")

        def log_message(self, *args):
            pass

    with ThreadingHTTPServer(("127.0.0.1", 0), Target) as target:
        thread = Thread(target=target.serve_forever, daemon=True)
        thread.start()
        try:
            project_id = int(base.rsplit("/", 1)[1])
            assert client.put(base, headers=headers,
                              json={"base_url": f"http://127.0.0.1:{target.server_port}"}).status_code == 200
            assert client.post("/api/v1/env-vars", headers=headers,
                               json={"name": "token", "value": "env-token", "project_id": project_id}).status_code == 200
            response = client.post(f"{base}/case-imports/data-driven", headers=headers,
                                   json={**dataset(), "selected": [0, 1]})
            assert response.status_code == 200, response.text
            assert response.json()["data"]["created"] == 2
            cases = client.get(f"{base}/cases", headers=headers).json()["data"]
            for case in cases:
                result = client.post(f"/api/v1/cases/{case['id']}/run", headers=headers).json()["data"]
                assert result["status"] == "success", result
            assert {body["count"] for _, _, body in seen} == {3, -1}
            assert all(token == "env-token" and isinstance(body["active"], bool) for _, token, body in seen)
            normal = next(body for _, _, body in seen if body["count"] == 3)
            assert normal["title"] == dataset()["rows"][0]["variables"]["title"]
            assert normal["metadata"] == {"tags": ["qa", "api"]} and normal["extra"] is None
            records = client.get(f"{base}/records", headers=headers).json()["data"]
            assert records["total"] == 2

            null_case = {
                "template": {"name": "空正文场景", "method": "POST", "url": "/items", "body_type": "json",
                             "body": '"{{payload}}"', "headers": {"X-Token": "{{token}}"},
                             "assertions": [{"type": "status_code", "value": 400}]},
                "rows": [{"name": "JSON null", "variables": {"payload": None}}], "selected": [0],
            }
            assert client.post(f"{base}/case-imports/data-driven", headers=headers, json=null_case).status_code == 200
            cases = client.get(f"{base}/cases", headers=headers).json()["data"]
            generated = next(case for case in cases if case["name"] == "空正文场景 · JSON null")
            result = client.post(f"/api/v1/cases/{generated['id']}/run", headers=headers).json()["data"]
            assert result["status"] == "success" and result["request"]["body"] == "null"
            assert seen[-1][2] is None
        finally:
            target.shutdown()
            thread.join(timeout=3)

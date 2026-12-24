import json

import httpx
import pytest

from app.core.exceptions import BizError
from app.db.base import get_db
from app.main import app
from app.models import RunRecord
from app.services.case_files import parse_cases, point_case
from app.services.executor import execute_case
from .conftest import register_and_login


def setup(client, username="case-file-owner"):
    token = register_and_login(client, json={"username": username, "password": "test123"}, admin=False).json()["data"]["access_token"]
    headers = {"Authorization": f"Bearer {token}"}
    project = client.post("/api/v1/projects", headers=headers, json={"name": username}).json()["data"]["id"]
    return headers, f"/api/v1/projects/{project}"


def test_export_edit_update_conflict_and_bulk_archive_preserve_evidence(client):
    headers, base = setup(client)
    case = client.post(base + "/cases", headers=headers, json={"name": "old", "url": "/items", "enabled": True}).json()["data"]
    exported = client.post(base + "/cases/export", headers=headers, json={"case_ids": [case["id"]]}).json()["data"]
    exported["cases"][0].update(name="corrected", assertions=[{"type": "status_code", "value": 422}])
    payload = {"document": json.dumps(exported), "mode": "update", "selected": [0]}
    assert client.post(base + "/case-imports/file/preview", headers=headers, json=payload).status_code == 200
    result = client.post(base + "/case-imports/file", headers=headers, json=payload)
    assert result.json()["data"]["updated"] == 1
    updated = client.get(f"/api/v1/cases/{case['id']}", headers=headers).json()["data"]
    assert updated["name"] == "corrected" and not updated["enabled"]
    assert updated["assertions"][0]["value"] == 422
    assert client.post(base + "/case-imports/file", headers=headers, json=payload).status_code == 409
    other_headers, other = setup(client, "other-file-owner")
    assert client.post(other + "/case-imports/file", headers=other_headers, json=payload).status_code == 409
    factory = app.dependency_overrides[get_db]()
    db = next(factory)
    db.add(RunRecord(case_id=case["id"], project_id=case["project_id"], case_name="old", status="failed"))
    db.commit()
    factory.close()
    assert client.post(base + "/cases/bulk-delete", headers=headers, json={"case_ids": [case["id"], 999999]}).status_code == 409
    assert client.get(f"/api/v1/cases/{case['id']}", headers=headers).status_code == 200
    response = client.post(base + "/cases/bulk-delete", headers=headers, json={"case_ids": [case["id"]]})
    assert response.json()["data"]["deleted"] == 1
    assert client.get(f"/api/v1/cases/{case['id']}", headers=headers).status_code == 404
    assert client.get(base + "/records", headers=headers).json()["data"]["total"] == 1


def test_file_import_is_atomic_validated_deduplicated_and_never_enabled(client):
    headers, base = setup(client)
    cases = [{"name": "negative", "method": "GET", "url": "/items?limit=0", "enabled": True,
              "assertions": [{"type": "status_code", "value": 422}]}]
    payload = {"document": json.dumps(cases), "selected": [0]}
    result = client.post(base + "/case-imports/file", headers=headers, json=payload).json()["data"]
    assert result["created"] == 1
    assert client.post(base + "/case-imports/file", headers=headers, json=payload).json()["data"]["skipped_existing"] == 1
    rows = client.get(base + "/cases", headers=headers).json()["data"]
    assert len(rows) == 1 and not rows[0]["enabled"]
    payload["document"] = json.dumps([*cases, {"name": "bad", "url": "/", "header": {"Secret": "do-not-echo"}}])
    response = client.post(base + "/case-imports/file", headers=headers, json=payload)
    assert response.status_code == 422 and "do-not-echo" not in response.text
    assert len(client.get(base + "/cases", headers=headers).json()["data"]) == 1


def test_csv_markdown_and_ambiguous_expected_codes():
    csv = 'name,method,url,assertions\nnegative,GET,/items,"[{""type"":""status_code"",""value"":422}]"'
    rows, _ = parse_cases(csv, "csv")
    assert rows[0]["case"]["assertions"][0]["value"] == 422
    markdown = '- [ ] **参数校验**（P0）\n  - 预期：返回 422\n  - 接口：GET /items?limit=0'
    rows, notes = parse_cases(markdown, "markdown")
    assert notes and rows[0]["case"]["assertions"][0]["value"] == 422
    with pytest.raises(BizError):
        parse_cases('[{"name":"bad","url":"/","headers":{"x":NaN}}]', "json")
    case, warnings = point_case({"title": "mixed", "expected": "page_size=50 返回 200；51 返回 422",
                                 "api": {"method": "GET", "url": "/items"}})
    assert not case.assertions and warnings


def test_ai_conversion_keeps_headers_body_and_negative_expectations(client, monkeypatch):
    from .test_doc_import import _set_mock_reply
    # Direct helper also verifies falsy JSON bodies are not discarded.
    case, warnings = point_case({"title": "negative", "expected": "返回 422", "api": {
        "method": "POST", "url": "/items", "body": False, "headers": {"X-CSRF-Protection": "1"}}})
    assert case.body == "false" and case.headers["X-CSRF-Protection"] == "1"
    assert case.assertions[0].value == 422 and not warnings
    point = {"title": "negative", "expected": "返回 422", "api": {
        "method": "POST", "url": "/items", "body": False, "params": {"page": 0},
        "headers": {"X-CSRF-Protection": "1"}}}
    _set_mock_reply(monkeypatch, json.dumps({"points": [point]}))
    headers, base = setup(client)
    doc = client.post(base + "/doc-imports/text", headers=headers, json={"text": "负向场景"}).json()["data"]
    response = client.post(f"/api/v1/doc-imports/{doc['id']}/convert", headers=headers, json={"indices": [0]})
    identifier = response.json()["data"]["case_ids"][0]
    saved = client.get(f"/api/v1/cases/{identifier}", headers=headers).json()["data"]
    assert saved["headers"] == point["api"]["headers"] and saved["params"] == {"page": 0}
    assert saved["body"] == "false" and saved["assertions"][0]["value"] == 422


def test_cookie_session_reused_only_within_one_explicit_client():
    seen = []
    def handle(request):
        seen.append(request.headers.get("cookie", ""))
        if request.url.path == "/login":
            return httpx.Response(200, headers={"set-cookie": "site_session=test-fixture; HttpOnly; Path=/"})
        return httpx.Response(200 if "site_session=test-fixture" in request.headers.get("cookie", "") else 401)
    def case(url, code):
        return {"url": "https://target.example.test" + url, "assertions": [{"type": "status_code", "value": code}]}
    with httpx.Client(transport=httpx.MockTransport(handle)) as first:
        assert execute_case(case("/login", 200), client=first)["status"] == "success"
        result = execute_case(case("/me", 200), client=first)
        assert result["status"] == "success" and "site_session" in result["request"]["headers"]["Cookie"]
    with httpx.Client(transport=httpx.MockTransport(handle)) as second:
        assert execute_case(case("/me", 401), client=second)["status"] == "success"
    assert seen == ["", "site_session=test-fixture", ""]


def test_worker_keeps_cookie_in_batch_but_not_between_batches(client, monkeypatch):
    from types import SimpleNamespace
    import worker.tasks as tasks
    from .test_batch_async import _patch_session_to_test_db
    headers, base = setup(client)
    client.put(base, headers=headers, json={"base_url": "https://target.example.test"})
    for order, path in enumerate(("/login", "/me")):
        client.post(base + "/cases", headers=headers, json={"name": path, "url": path, "sort": order,
                    "assertions": [{"type": "status_code", "value": 200}]})
    monkeypatch.setattr(tasks.execute_batch, "delay", lambda _: SimpleNamespace(id="mock-task"))
    _patch_session_to_test_db(client, monkeypatch)
    cookies = []
    original = httpx.Client
    def handle(request):
        cookies.append(request.headers.get("cookie", ""))
        if request.url.path == "/login":
            return httpx.Response(200, headers={"set-cookie": "session=test-cookie; Path=/; HttpOnly"})
        return httpx.Response(200 if request.headers.get("cookie") == "session=test-cookie" else 401)
    monkeypatch.setattr(httpx, "Client", lambda **kw: original(transport=httpx.MockTransport(handle), **kw))
    for _ in range(2):
        run = client.post(base + "/cases/run-async", headers=headers).json()["data"]
        assert tasks._run_batch(run["id"])["summary"]["success"] == 2
    assert cookies == ["", "session=test-cookie", "", "session=test-cookie"]

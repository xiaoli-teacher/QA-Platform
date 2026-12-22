from .conftest import register_and_login
from datetime import datetime, timedelta
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
import json
from threading import Thread
from types import SimpleNamespace

import pytest

from app.db import base
from app.main import app
from app.models.task_schedule import TaskSchedule
from worker import scheduler, tasks


@pytest.fixture
def blog():
    class Handler(BaseHTTPRequestHandler):
        def do_GET(self):
            self.send_response(200)
            self.send_header("Content-Type", "application/json")
            self.end_headers()
            self.wfile.write(json.dumps({"site": self.headers.get("X-Site")}).encode())

        def log_message(self, *args):
            pass

    with ThreadingHTTPServer(("127.0.0.1", 0), Handler) as server:
        thread = Thread(target=server.serve_forever, daemon=True)
        thread.start()
        try:
            yield f"http://127.0.0.1:{server.server_port}"
        finally:
            server.shutdown()
            thread.join()


def setup_blog(client, url):
    credentials = {"username": "environment_user", "password": "test123"}
    assert register_and_login(client, json=credentials).status_code == 200
    token = client.post("/api/v1/auth/login", json=credentials).json()["data"]["access_token"]
    headers = {"Authorization": f"Bearer {token}"}
    project = client.post("/api/v1/projects", headers=headers, json={"name": "博客", "base_url": url}).json()["data"]
    path = f"/api/v1/projects/{project['id']}"
    case = client.post(f"{path}/cases", headers=headers, json={
        "name": "博客探活", "url": "/health", "headers": {"X-Site": "{{site}}"},
        "assertions": [{"type": "status_code", "op": "eq", "value": 200}],
    }).json()["data"]
    return headers, project["id"], path, case["id"]


def test_single_run_environment_precedence_and_absolute_url_guard(client, blog):
    headers, pid, project, cid = setup_blog(client, blog)
    other = client.post("/api/v1/projects", headers=headers, json={"name": "另一个项目"}).json()["data"]["id"]
    client.post("/api/v1/env-vars", headers=headers, json={"name": "site", "value": "global"})
    client.post("/api/v1/env-vars", headers=headers, json={"project_id": pid, "name": "site", "value": "project"})
    payload = {"name": "测试站", "base_url": f"{blog}/testing", "variables": {"site": "testing"}}
    env = client.post(f"{project}/environments", headers=headers, json=payload).json()["data"]
    assert client.get(f"/api/v1/projects/{other}/environments/{env['id']}", headers=headers).status_code == 404
    assert client.post(f"{project}/environments", headers=headers, json=payload).status_code == 409
    assert "variables" not in client.get(f"{project}/environments", headers=headers).json()["data"][0]
    assert client.post(f"{project}/environments", headers=headers,
                       json={**payload, "base_url": f"{blog}/testing?"}).status_code == 422

    path = f"/api/v1/cases/{cid}/run"
    result = client.post(path, headers=headers).json()["data"]
    assert result["request"]["url"] == f"{blog}/health" and result["response"]["json"]["site"] == "project"
    params = {"environment_id": env["id"]}
    result = client.post(path, headers=headers, params=params).json()["data"]
    assert result["request"]["url"] == f"{blog}/testing/health" and result["response"]["json"]["site"] == "testing"
    record = client.get(f"/api/v1/records/{result['record_id']}", headers=headers).json()["data"]
    assert record["response"]["environment"]["name"] == "测试站"

    client.put(f"/api/v1/cases/{cid}", headers=headers, json={"url": f"{blog}/health"})
    rejected = client.post(path, headers=headers, params=params).json()["data"]
    assert rejected["error_kind"] == "configuration" and rejected["status_code"] is None
    history = client.get(f"/api/v1/records/{rejected['record_id']}", headers=headers).json()["data"]
    assert history["error_kind"] == "configuration"


def test_trial_uses_named_environment_and_preserves_case_history(client, blog):
    headers, pid, project, cid = setup_blog(client, blog)
    env = client.post(f"{project}/environments", headers=headers, json={
        "name": "测试站", "base_url": f"{blog}/testing", "variables": {"site": "draft-scope"},
    }).json()["data"]
    other = client.post(f"{project}/cases", headers=headers, json={
        "name": "另一条用例", "url": "/other", "assertions": [{"type": "status_code", "value": 200}],
    }).json()["data"]
    for case_id in (cid, other["id"]):
        assert client.post(f"/api/v1/cases/{case_id}/run", headers=headers).status_code == 200

    draft = {
        "project_id": pid, "method": "GET", "url": "/draft", "headers": {"X-Site": "{{site}}"},
        "assertions": [{"type": "json", "path": "$.site", "value": "draft-scope"}],
    }
    response = client.post("/api/v1/cases/debug", headers=headers, params={"environment_id": env["id"]}, json=draft)
    result = response.json()["data"]
    assert result["status"] == "success" and result["request"]["url"] == f"{blog}/testing/draft"
    assert result["response"]["environment"]["id"] == env["id"]
    assert "record_id" not in result
    published = client.get(f"/api/v1/cases/{cid}", headers=headers).json()["data"]
    assert published["url"] == "/health"
    assert len(client.get(f"{project}/cases", headers=headers).json()["data"]) == 2

    history_url = f"{project}/records"
    history = client.get(history_url, headers=headers, params={"case_id": cid, "status": "success"}).json()["data"]
    assert history["total"] == 1 and [row["case_id"] for row in history["items"]] == [cid]
    assert client.get(history_url, headers=headers).json()["data"]["total"] == 2
    assert client.get(history_url, headers=headers, params={"case_id": cid, "status": "failed"}).json()["data"]["total"] == 0
    assert client.post("/api/v1/cases/debug", headers=headers, json={**draft, "project_id": pid + 100}).status_code == 404


def test_queued_environment_revision_and_scheduler_binding(client, blog, monkeypatch):
    headers, _, project, cid = setup_blog(client, blog)
    payload = {"name": "预发", "base_url": f"{blog}/testing", "variables": {"site": "first"}}
    env = client.post(f"{project}/environments", headers=headers, json=payload).json()["data"]
    suite = client.post(f"{project}/regression-suites", headers=headers,
                        json={"name": "博客冒烟", "case_ids": [cid]}).json()["data"]
    fired = []
    factory = app.dependency_overrides[base.get_db]

    def db_session():
        return next(factory())

    def delay(batch_id):
        fired.append(batch_id)
        return SimpleNamespace(id=f"task-{batch_id}")

    monkeypatch.setattr(base, "SessionLocal", db_session)
    monkeypatch.setattr(tasks.execute_batch, "delay", delay)
    suite_run = f"{project}/regression-suites/{suite['id']}/run"
    pending = client.post(suite_run, headers=headers, params={"environment_id": env["id"]}).json()["data"]
    assert pending["environment"]["revision"] == 1
    url = f"{project}/environments/{env['id']}"
    payload["variables"]["site"] = "changed"
    assert client.put(url, headers=headers, json=payload).json()["data"]["revision"] == 2
    assert not tasks._run_batch(pending["id"])["ok"]
    interrupted = client.get(f"/api/v1/batch-runs/{pending['id']}/detail", headers=headers).json()["data"]
    assert interrupted["status"] == "error" and interrupted["results"] == []
    assert "已修改" in interrupted["error_message"]
    assert interrupted["environment"]["revision"] == 1

    plan = {"name": "每小时冒烟", "cron": "0 * * * *", "suite_id": suite["id"], "environment_id": env["id"]}
    saved = client.post(f"{project}/schedules", headers=headers, json=plan).json()["data"]
    assert client.delete(url, headers=headers).status_code == 409
    plan.pop("environment_id")
    updated = client.put(f"/api/v1/schedules/{saved['id']}", headers=headers, json=plan).json()["data"]
    assert updated["environment_id"] == env["id"]
    with db_session() as db:
        db.get(TaskSchedule, saved["id"]).next_fire_at = datetime.now() - timedelta(minutes=1)
        db.commit()
    assert scheduler.fire_due(db_session) == 1
    batch_id = fired[-1]
    assert tasks._run_batch(batch_id)["ok"]
    details = client.get(f"/api/v1/batch-runs/{batch_id}/detail", headers=headers).json()["data"]
    assert details["environment"]["revision"] == 2
    assert details["results"][0]["request"]["url"] == f"{blog}/testing/health"
    assert details["results"][0]["response"]["json"]["site"] == "changed"
    report = client.get(f"/api/v1/batch-runs/{batch_id}/report", headers=headers).text
    assert "预发" in report and "/testing" in report and ">changed<" not in report

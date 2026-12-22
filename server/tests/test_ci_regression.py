import json

import httpx
import pytest

from run_regression import RegressionError, quality_passed, resume_regression, run_regression
from .test_cases_api import target
from .test_data_driven import context


@pytest.mark.parametrize("status,success,failed,error,expected", [
    ("success", 2, 0, 0, True), ("failed", 1, 1, 0, False),
    ("error", 2, 0, 0, False), ("success", 1, 0, 0, False), ("failed", 1, 0, 1, False),
])
def test_ci_gate_rejects_failures_task_errors_and_incomplete_counters(status, success, failed, error, expected):
    result = {"status": status, "total": 2, "done": 2, "success": success, "failed": failed, "error": error}
    assert quality_passed(result) is expected


def test_ci_runs_suite_in_environment_and_exports_report(tmp_path):
    seen = []

    def handle(request):
        seen.append(request)
        if request.method == "POST":
            return httpx.Response(200, json={"code": 0, "data": {"id": 7, "status": "pending"}})
        if request.url.path.endswith("/report"):
            return httpx.Response(200, text="<html>QA report</html>", headers={"content-type": "text/html"})
        return httpx.Response(200, json={"code": 0, "data": {
            "id": 7, "status": "failed", "total": 2, "done": 2, "success": 1, "failed": 1, "error": 0}})

    with httpx.Client(base_url="http://qa.test/api/v1/", transport=httpx.MockTransport(handle)) as client:
        result = run_regression(client, 2, 3, environment_id=4, poll_interval=0, output_dir=tmp_path)
    assert result == 1
    assert seen[0].url.path == "/api/v1/projects/2/regression-suites/3/run"
    assert seen[0].url.params["environment_id"] == "4" and seen[0].url.params["trigger"] == "ci"
    assert (tmp_path / "report-7.html").exists()
    assert json.loads((tmp_path / "summary-7.json").read_text(encoding="utf-8"))["quality_gate"]["passed"] is False
    assert json.loads((tmp_path / "summary-7.json").read_text(encoding="utf-8"))["artifacts"]["complete"] is True


def test_report_export_failure_is_marked_and_can_be_resumed_without_submission(tmp_path, monkeypatch):
    monkeypatch.setattr("run_regression.time.sleep", lambda _: None)
    report_available = False
    methods = []
    failures = 0
    completed = {"id": 9, "status": "success", "total": 1, "done": 1, "success": 1, "failed": 0, "error": 0}

    def handle(request):
        nonlocal failures
        methods.append(request.method)
        if request.url.path.endswith("/report"):
            if not report_available:
                failures += 1
                return httpx.Response(503)
            return httpx.Response(200, text="<html>Recovered report</html>", headers={"content-type": "text/html"})
        return httpx.Response(200, json={"code": 0, "data": completed})

    with httpx.Client(base_url="http://qa.test/api/v1/", transport=httpx.MockTransport(handle)) as client:
        with pytest.raises(httpx.HTTPStatusError):
            run_regression(client, 1, 1, output_dir=tmp_path)
        summary = json.loads((tmp_path / "summary-9.json").read_text(encoding="utf-8"))
        assert summary["quality_gate"]["passed"] and not summary["artifacts"]["complete"]
        assert failures == 3 and not (tmp_path / "report-9.html").exists()
        report_available = True
        assert resume_regression(client, 9, output_dir=tmp_path) == 0
    assert methods.count("POST") == 1
    assert json.loads((tmp_path / "summary-9.json").read_text(encoding="utf-8"))["artifacts"]["complete"]
    assert sorted(path.name for path in tmp_path.iterdir()) == ["report-9.html", "summary-9.json"]


def test_transient_report_download_is_retried(tmp_path, monkeypatch):
    monkeypatch.setattr("run_regression.time.sleep", lambda _: None)
    requests = 0

    def handle(request):
        nonlocal requests
        if request.url.path.endswith("/report"):
            requests += 1
            if requests == 1:
                raise httpx.ReadError("temporary disconnect", request=request)
            return httpx.Response(200, text="<html>Report</html>", headers={"content-type": "text/html"})
        return httpx.Response(200, json={"code": 0, "data": {
            "id": 3, "status": "success", "total": 1, "done": 1, "success": 1, "failed": 0, "error": 0}})

    with httpx.Client(base_url="http://qa.test/api/v1/", transport=httpx.MockTransport(handle)) as client:
        assert resume_regression(client, 3, output_dir=tmp_path) == 0
    assert requests == 2


def test_interrupted_export_preserves_existing_report_and_removes_temporary_files(tmp_path, monkeypatch):
    import os

    report_path = tmp_path / "report-3.html"
    report_path.write_text("previous complete report", encoding="utf-8")
    replace = os.replace

    def interrupt_report(source, destination):
        if destination == report_path:
            raise OSError("simulated interrupted replacement")
        replace(source, destination)

    monkeypatch.setattr("run_regression.os.replace", interrupt_report)

    def handle(request):
        if request.url.path.endswith("/report"):
            return httpx.Response(200, text="<html>New report</html>", headers={"content-type": "text/html"})
        return httpx.Response(200, json={"code": 0, "data": {
            "id": 3, "status": "success", "total": 1, "done": 1, "success": 1, "failed": 0, "error": 0}})

    with httpx.Client(base_url="http://qa.test/api/v1/", transport=httpx.MockTransport(handle)) as client:
        with pytest.raises(OSError):
            resume_regression(client, 3, output_dir=tmp_path)
    assert report_path.read_text(encoding="utf-8") == "previous complete report"
    assert not json.loads((tmp_path / "summary-3.json").read_text(encoding="utf-8"))["artifacts"]["complete"]
    assert not list(tmp_path.glob(".*"))


def test_ci_timeout_never_reports_success():
    def handle(request):
        return httpx.Response(200, json={"code": 0, "data": {"id": 7, "status": "pending"}})

    with httpx.Client(base_url="http://qa.test/api/v1/", transport=httpx.MockTransport(handle)) as client:
        with pytest.raises(RegressionError, match="超时"):
            run_regression(client, 2, 3, timeout=0, poll_interval=0)


def test_ci_entry_runs_real_contract_assertions_and_exports_platform_report(client, context, target, monkeypatch, tmp_path):
    from types import SimpleNamespace
    from sqlalchemy.orm import sessionmaker
    from app.db import base as database
    from worker import tasks

    headers, base = context
    dependency = client.app.dependency_overrides[database.get_db]()
    session = next(dependency)
    monkeypatch.setattr(database, "SessionLocal", sessionmaker(bind=session.get_bind(), expire_on_commit=False))

    def run_now(batch_id):
        assert tasks._run_batch(batch_id)["ok"]
        return SimpleNamespace(id=f"ci-test-{batch_id}")

    monkeypatch.setattr(tasks.execute_batch, "delay", run_now)
    assert client.put(base, headers=headers, json={"base_url": target}).status_code == 200
    cases = []
    for kind in ("string", "integer"):
        response = client.post(f"{base}/cases", headers=headers, json={
            "name": f"健康检查 {kind}", "url": "/health", "assertions": [{
                "type": "json_schema", "value": {"type": "object", "required": ["status"],
                                                   "properties": {"status": {"type": kind}}}}],
        })
        assert response.status_code == 200, response.text
        cases.append(response.json()["data"]["id"])
    suite = client.post(f"{base}/regression-suites", headers=headers,
                        json={"name": "契约回归", "case_ids": cases}).json()["data"]

    def forward(request):
        response = client.request(request.method, request.url.raw_path.decode(),
                                  headers=dict(request.headers), content=request.content)
        return httpx.Response(response.status_code, headers=response.headers, content=response.content)

    try:
        with httpx.Client(base_url="http://qa.test/api/v1/", headers=headers, transport=httpx.MockTransport(forward)) as ci:
            assert run_regression(ci, int(base.rsplit("/", 1)[1]), suite["id"], output_dir=tmp_path) == 1
        summary_file, = tmp_path.glob("summary-*.json")
        result = json.loads(summary_file.read_text(encoding="utf-8"))
        assert result["batch"]["trigger"] == "ci" and result["batch"]["failed"] == 1
        report, = tmp_path.glob("report-*.html")
        assert "JSON 结构契约" in report.read_text(encoding="utf-8")

        assert client.put(f"/api/v1/cases/{cases[1]}", headers=headers,
                          json={"assertions": [{"type": "json_schema", "value": {"type": "invalid"}}]}).status_code == 200
        checked = client.post(f"{base}/cases/preflight", headers=headers, json={"case_ids": cases}).json()["data"]
        assert any("结构契约" in issue for step in checked["steps"] for issue in step["issues"])
    finally:
        dependency.close()

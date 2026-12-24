"""Regression suite workflow and recovery around interrupted batch runs."""
from .conftest import register_and_login
from datetime import datetime, timedelta
from types import SimpleNamespace

from app.db import base
from app.main import app
from app.models.batch_run import BatchRun
from app.models.environment import BatchTarget
from app.models.project import utcnow
from app.models.regression import BatchCaseSnapshot, BatchExecution, BatchStep
from app.models.task_schedule import TaskSchedule
from worker import scheduler, tasks


def prepare(client):
    user = {"username": "blogtester", "password": "test123"}
    assert register_and_login(client, json=user).status_code == 200
    token = client.post("/api/v1/auth/login", json=user).json()["data"]["access_token"]
    headers = {"Authorization": f"Bearer {token}"}
    project = client.post("/api/v1/projects", headers=headers, json={
        "name": "个人博客", "base_url": "http://127.0.0.1:9",
    }).json()["data"]
    path = f"/api/v1/projects/{project['id']}"
    cases = [
        client.post(f"{path}/cases", headers=headers, json={"name": name, "url": url, "sort": index}).json()["data"]
        for index, (name, url) in enumerate([("文章列表", "/posts"), ("文章详情", "/posts/1"), ("不存在的文章", "/posts/999")])
    ]
    return headers, path, cases


def test_ordered_suite_and_schedule_share_the_batch_pipeline(client, monkeypatch):
    headers, path, cases = prepare(client)
    db_factory = app.dependency_overrides[base.get_db]
    monkeypatch.setattr(base, "SessionLocal", lambda: next(db_factory()))
    dispatched = []
    executed = []

    def fake_delay(batch_id):
        dispatched.append(batch_id)
        return SimpleNamespace(id=f"fake-{batch_id}")

    def fake_execute(case, *, base_url, variables, relative_only=False, client=None):
        executed.append(case["id"])
        return {
            "status": "success", "status_code": 200, "duration_ms": 1,
            "request": {}, "response": {}, "assertions": [], "extracted": {}, "error_message": "",
        }

    monkeypatch.setattr(tasks.execute_batch, "delay", fake_delay)
    monkeypatch.setattr(tasks, "execute_case", fake_execute)
    ids = [cases[1]["id"], cases[0]["id"]]
    suites = f"{path}/regression-suites"
    suite_response = client.post(suites, headers=headers, json={"name": "博客冒烟", "case_ids": ids})
    assert suite_response.status_code == 200
    suite_id = suite_response.json()["data"]["id"]

    submitted = client.post(f"{suites}/{suite_id}/run", headers=headers).json()["data"]
    assert submitted["total"] == 2
    assert submitted["id"] == dispatched[0]

    # 排队之后的编辑只影响后续批次。
    assert client.put(f"{suites}/{suite_id}", headers=headers, json={
        "name": "博客冒烟", "case_ids": [cases[2]["id"]],
    }).status_code == 200
    assert tasks._run_batch(submitted["id"])["ok"]
    assert executed == ids
    assert tasks._run_batch(submitted["id"])["skipped"]
    assert executed == ids
    detail = client.get(f"/api/v1/batch-runs/{submitted['id']}/detail", headers=headers).json()["data"]
    assert [row["case_id"] for row in detail["results"]] == ids

    response = client.post(f"{path}/schedules", headers=headers, json={
        "name": "每小时博客回归", "cron": "0 * * * *", "suite_id": suite_id,
    })
    assert response.status_code == 200
    schedule_id = response.json()["data"]["id"]
    assert client.delete(f"{suites}/{suite_id}", headers=headers).status_code == 409
    rows = client.get(f"{path}/schedules", headers=headers).json()["data"]
    assert rows[0]["suite_id"] == suite_id
    with next(db_factory()) as db:
        db.get(TaskSchedule, schedule_id).next_fire_at = datetime.now() - timedelta(minutes=1)
        db.commit()
    assert scheduler.fire_due(base.SessionLocal) == 1
    assert scheduler.fire_due(base.SessionLocal) == 0
    assert tasks._run_batch(dispatched[-1])["ok"]
    assert executed == [*ids, cases[2]["id"]]


def test_queued_batch_keeps_submitted_case_definitions_after_edits_and_deletion(client, monkeypatch):
    headers, path, cases = prepare(client)
    factory = app.dependency_overrides[base.get_db]
    monkeypatch.setattr(base, "SessionLocal", lambda: next(factory()))
    monkeypatch.setattr(tasks.execute_batch, "delay", lambda _: SimpleNamespace(id="snapshot-task"))
    submitted = client.post(f"{path}/cases/run-async", headers=headers).json()["data"]
    assert submitted["has_case_snapshot"]
    assert client.put(f"/api/v1/cases/{cases[0]['id']}", headers=headers, json={
        "url": "/changed", "headers": {"X-Changed": "new"},
        "assertions": [{"type": "status_code", "value": 204}],
    }).status_code == 200
    assert client.put(f"/api/v1/cases/{cases[1]['id']}", headers=headers, json={"enabled": False}).status_code == 200
    assert client.delete(f"/api/v1/cases/{cases[2]['id']}", headers=headers).status_code == 200
    executed = []

    def execute(case, **kwargs):
        executed.append(case)
        return {"status": "success", "status_code": 200, "duration_ms": 1, "request": {},
                "response": {}, "assertions": [], "extracted": {}, "error_message": ""}

    monkeypatch.setattr(tasks, "execute_case", execute)
    assert tasks._run_batch(submitted["id"])["ok"]
    assert [case["id"] for case in executed] == [case["id"] for case in cases]
    assert [case["url"] for case in executed] == [case["url"] for case in cases]
    assert executed[0]["headers"] == cases[0]["headers"] and executed[0]["assertions"] == cases[0]["assertions"]
    report = client.get(f"/api/v1/batch-runs/{submitted['id']}/report", headers=headers)
    assert "提交时的快照" in report.text


def test_legacy_batch_without_snapshot_keeps_its_execution_path(client, monkeypatch):
    headers, path, cases = prepare(client)
    factory = app.dependency_overrides[base.get_db]
    monkeypatch.setattr(base, "SessionLocal", lambda: next(factory()))
    monkeypatch.setattr(tasks.execute_batch, "delay", lambda _: SimpleNamespace(id="legacy-task"))
    batch = client.post(f"{path}/cases/run-async", headers=headers).json()["data"]
    with next(factory()) as db:
        db.delete(db.get(BatchCaseSnapshot, batch["id"]))
        db.commit()
    client.put(f"/api/v1/cases/{cases[0]['id']}", headers=headers, json={"url": "/legacy-edited"})
    urls = []

    def execute(case, **kwargs):
        urls.append(case["url"])
        return {"status": "success", "status_code": 200, "duration_ms": 1, "request": {},
                "response": {}, "assertions": [], "extracted": {}, "error_message": ""}

    monkeypatch.setattr(tasks, "execute_case", execute)
    assert tasks._run_batch(batch["id"])["ok"] and urls[0] == "/legacy-edited"
    assert not client.get(f"/api/v1/batch-runs/{batch['id']}", headers=headers).json()["data"]["has_case_snapshot"]


def test_selected_run_keeps_explicit_order_scope_and_environment(client, monkeypatch):
    headers, project, cases = prepare(client)
    factory = app.dependency_overrides[base.get_db]
    monkeypatch.setattr(base, "SessionLocal", lambda: next(factory()))
    dispatched, executed = [], []

    def delay(batch_id):
        dispatched.append(batch_id)
        return SimpleNamespace(id=f"selected-{batch_id}")

    def execute(case, *, base_url, variables, relative_only, client=None):
        executed.append((case["id"], base_url, variables.get("site"), variables.get("article_id"), relative_only))
        extracted = {"article_id": "42"} if case["id"] == cases[2]["id"] else {}
        return {"status": "success", "status_code": 200, "duration_ms": 1, "request": {},
                "response": {}, "assertions": [], "extracted": extracted, "error_message": ""}

    monkeypatch.setattr(tasks.execute_batch, "delay", delay)
    monkeypatch.setattr(tasks, "execute_case", execute)
    target = "http://127.0.0.1:9/testing"
    environment = client.post(f"{project}/environments", headers=headers, json={
        "name": "测试站", "base_url": target, "variables": {"site": "test"},
    }).json()["data"]
    draft = client.post(f"{project}/cases", headers=headers, json={
        "name": "未审核", "url": "/draft", "enabled": False,
    }).json()["data"]
    other = client.post("/api/v1/projects", headers=headers, json={"name": "其他项目"}).json()["data"]
    foreign = client.post(f"/api/v1/projects/{other['id']}/cases", headers=headers, json={
        "name": "其他用例", "url": "/other",
    }).json()["data"]
    ids = [cases[2]["id"], cases[0]["id"]]
    url = f"{project}/cases/run-selected"
    params = {"environment_id": environment["id"]}

    assert client.post(url, json={"case_ids": ids}).status_code == 401
    for invalid_ids in ([], [ids[0], ids[0]], [str(ids[0])]):
        assert client.post(url, headers=headers, params=params, json={"case_ids": invalid_ids}).status_code == 422
    for invalid_id in (draft["id"], foreign["id"], foreign["id"] + 100):
        response = client.post(url, headers=headers, params=params, json={"case_ids": [ids[0], invalid_id]})
        assert response.status_code == 400
    assert dispatched == []

    submission = client.post(url, headers=headers, params=params, json={"case_ids": ids}).json()["data"]
    assert submission["total"] == 2 and submission["environment"]["id"] == environment["id"]
    assert submission["name"].endswith("执行所选")
    assert dispatched == [submission["id"]]
    assert client.get(f"{project}/regression-suites", headers=headers).json()["data"] == []
    assert tasks._run_batch(submission["id"])["ok"]
    assert executed == [(ids[0], target, "test", None, True), (ids[1], target, "test", "42", True)]
    detail = client.get(f"/api/v1/batch-runs/{submission['id']}/detail", headers=headers).json()["data"]
    assert [row["case_id"] for row in detail["results"]] == ids
    assert client.get(f"{project}/records", headers=headers).json()["data"]["total"] == 2

    queued = client.post(url, headers=headers, params=params, json={"case_ids": ids}).json()["data"]
    client.put(f"/api/v1/cases/{ids[1]}", headers=headers, json={"enabled": False})
    assert tasks._run_batch(queued["id"])["ok"]
    assert len(executed) == 4
    detail = client.get(f"/api/v1/batch-runs/{queued['id']}/detail", headers=headers).json()["data"]
    assert detail["status"] == "success" and detail["has_case_snapshot"]
    assert client.post(url, headers=headers, params=params, json={"case_ids": ids}).status_code == 400


def test_dispatch_failure_is_recorded_for_manual_and_scheduled_batches(client, monkeypatch):
    headers, path, _ = prepare(client)
    db_factory = app.dependency_overrides[base.get_db]

    def offline(_batch_id):
        raise ConnectionError("broker unreachable")

    monkeypatch.setattr(tasks.execute_batch, "delay", offline)
    response = client.post(f"{path}/cases/run-async", headers=headers)
    assert response.status_code == 503
    schedule = client.post(f"{path}/schedules", headers=headers, json={
        "name": "博客回归", "cron": "* * * * *",
    }).json()["data"]
    with next(db_factory()) as db:
        db.get(TaskSchedule, schedule["id"]).next_fire_at = datetime.now() - timedelta(seconds=30)
        db.commit()
    def factory():
        return next(db_factory())

    assert scheduler.fire_due(factory) == 0
    assert scheduler.fire_due(factory) == 0
    rows = client.get(f"{path}/batch-runs", headers=headers).json()["data"]["items"]
    assert len(rows) == 2
    assert all(row["status"] == "error" and row["finished_at"] and row["error_message"] for row in rows)


def test_worker_loss_preserves_completed_steps_and_reports_reason(client, monkeypatch):
    headers, path, cases = prepare(client)
    db_factory = app.dependency_overrides[base.get_db]
    monkeypatch.setattr(base, "SessionLocal", lambda: next(db_factory()))
    monkeypatch.setattr(tasks.execute_batch, "delay", lambda _: SimpleNamespace(id="queued"))
    batch_id = client.post(f"{path}/cases/run-async", headers=headers).json()["data"]["id"]
    calls = []

    def fake_execute(case, *, base_url, variables, relative_only=False, client=None):
        calls.append(case["id"])
        if len(calls) == 2:
            raise SystemExit("simulate a worker terminating without marking the run")
        return {"status": "success", "status_code": 200, "duration_ms": 1, "request": {},
                "response": {}, "assertions": [], "extracted": {}, "error_message": ""}

    monkeypatch.setattr(tasks, "execute_case", fake_execute)
    try:
        tasks._run_batch(batch_id)
    except SystemExit:
        pass
    assert tasks._run_batch(batch_id)["skipped"]
    assert calls == [cases[0]["id"], cases[1]["id"]]
    with next(db_factory()) as db:
        assert db.get(BatchRun, batch_id).status == "running"
        db.get(BatchExecution, batch_id).activity_at = utcnow() - timedelta(minutes=3)
        db.commit()
    recent = client.get("/api/v1/stats/recent-batches", headers=headers, params={"attention_only": True})
    assert recent.json()["data"][0]["id"] == batch_id
    detail = client.get(f"/api/v1/batch-runs/{batch_id}/detail", headers=headers).json()["data"]
    assert detail["status"] == "error"
    assert detail["done"] == 1 and [row["case_id"] for row in detail["results"]] == [cases[0]["id"]]
    report = client.get(f"/api/v1/batch-runs/{batch_id}/report", headers=headers)
    assert "已失联" in report.text and "文章列表" in report.text


def test_replay_keeps_original_target_scope_and_order(client, monkeypatch):
    headers, path, cases = prepare(client)
    factory = app.dependency_overrides[base.get_db]
    monkeypatch.setattr(base, "SessionLocal", lambda: next(factory()))
    dispatched = []
    calls = []

    def delay(batch_id):
        dispatched.append(batch_id)
        return SimpleNamespace(id=f"task-{batch_id}")

    def execute(case, *, base_url, variables, relative_only=False, client=None):
        calls.append((case["id"], case["url"], base_url, variables.get("chain_token")))
        failed = case["url"] == "/posts/1"
        return {"status": "failed" if failed else "success", "status_code": 500 if failed else 200,
                "duration_ms": 1, "request": {}, "response": {}, "assertions": [], "error_message": "",
                "extracted": {"chain_token": "fixture"} if case["id"] == cases[0]["id"] else {}}

    monkeypatch.setattr(tasks.execute_batch, "delay", delay)
    monkeypatch.setattr(tasks, "execute_case", execute)
    ids = [cases[0]["id"], cases[1]["id"]]
    suites = f"{path}/regression-suites"
    suite = client.post(suites, headers=headers, json={"name": "博客冒烟", "case_ids": ids}).json()["data"]
    suite_path = f"{suites}/{suite['id']}"
    original_id = client.post(f"{suite_path}/run", headers=headers).json()["data"]["id"]
    assert tasks._run_batch(original_id)["ok"]
    original_path = f"/api/v1/batch-runs/{original_id}"
    original = client.get(f"{original_path}/detail", headers=headers).json()["data"]
    assert original["status"] == "failed" and original["can_replay"]

    # 套件选择、项目默认地址和单个用例之后均发生变化。
    client.put(suite_path, headers=headers, json={"name": "博客冒烟", "case_ids": [cases[2]["id"]]})
    client.put(path, headers=headers, json={"base_url": "http://127.0.0.1:10"})
    client.put(f"/api/v1/cases/{ids[1]}", headers=headers, json={"url": "/posts/2"})
    assert client.post(f"{original_path}/replay", headers=headers, json={"confirmed": False}).status_code == 422
    replay = client.post(f"{original_path}/replay", headers=headers, json={"confirmed": True}).json()["data"]
    assert replay["trigger"] == "replay" and replay["source_batch_id"] == original_id
    assert replay["environment"]["base_url"] == original["environment"]["base_url"]
    assert client.post(f"{original_path}/replay", headers=headers, json={"confirmed": True}).status_code == 409
    assert dispatched == [original_id, replay["id"]]
    assert tasks._run_batch(replay["id"])["ok"]
    assert calls[2:] == [
        (ids[0], "/posts", original["environment"]["base_url"], None),
        (ids[1], "/posts/2", original["environment"]["base_url"], "fixture"),
    ]
    result = client.get(f"/api/v1/batch-runs/{replay['id']}/detail", headers=headers).json()["data"]
    assert result["status"] == "success" and not result["can_replay"]
    assert client.get(f"{original_path}/detail", headers=headers).json()["data"]["status"] == "failed"
    report = client.get(f"/api/v1/batch-runs/{replay['id']}/report", headers=headers).text
    assert f"原批次 #{original_id}" in report
    comparison_path = f"/api/v1/batch-runs/{replay['id']}"
    baselines = client.get(f"{comparison_path}/comparison-baselines", headers=headers).json()["data"]
    assert baselines["source_batch_id"] == original_id
    assert [row["id"] for row in baselines["items"]] == [original_id]
    comparison = client.get(f"{comparison_path}/compare", params={"baseline_id": original_id},
                            headers=headers).json()["data"]
    assert comparison["counts"]["recovered"] == 1 and comparison["counts"]["still_passing"] == 1
    assert comparison["environment_relation"] == "same"


def test_batch_comparison_keeps_unrecorded_results_separate(client):
    headers, path, _ = prepare(client)
    project_id = int(path.rsplit("/", 1)[-1])
    other_id = client.post("/api/v1/projects", headers=headers, json={"name": "其他项目"}).json()["data"]["id"]
    api = "/api/v1/batch-runs"
    before_results = [
        {"case_id": 1, "case_name": "旧名称", "status": "success"},
        {"case_id": 2, "status": "error"},
        {"case_id": 3, "status": "failed"},
        {"case_id": 4, "status": "success"},
        {"case_id": 5, "status": "success"},
        {"case_id": 6, "status": "failed"},
        {"case_name": "缺少用例 ID", "status": "failed"},
    ]
    after_results = [
        {"case_id": 7, "status": "success"},
        {"case_id": 4, "status": "success"},
        {"case_id": 3, "status": "error", "error_kind": "timeout"},
        {"case_id": 2, "status": "success"},
        {"case_id": 1, "case_name": "新名称", "status": "failed", "status_code": 503,
         "request": {"headers": {"Authorization": "stored-token"}}},
    ]
    factory = app.dependency_overrides[base.get_db]
    with next(factory()) as db:
        baseline = BatchRun(project_id=project_id, status="failed", total=7, done=7, results=before_results)
        foreign = BatchRun(project_id=other_id, status="success", total=1, done=1, results=before_results[:1])
        pending = BatchRun(project_id=project_id, status="pending", total=1, done=0)
        db.add_all([baseline, foreign, pending])
        db.flush()
        current = BatchRun(project_id=project_id, status="error", total=6, done=5)
        db.add(current)
        db.flush()
        db.add(BatchExecution(batch_id=current.id, case_ids=[7, 4, 3, 2, 1, 5], activity_at=utcnow()))
        db.add_all(BatchStep(batch_id=current.id, position=i, result=row) for i, row in enumerate(after_results))
        db.add_all([
            BatchTarget(batch_id=baseline.id, environment_id=1, name="测试",
                        base_url="https://example.test", revision=1),
            BatchTarget(batch_id=current.id, environment_id=1, name="测试",
                        base_url="https://example.test", revision=2),
        ])
        db.commit()

    assert client.get(f"{api}/{current.id}/comparison-baselines").status_code == 401
    candidates = client.get(f"{api}/{current.id}/comparison-baselines", headers=headers).json()["data"]
    assert [row["id"] for row in candidates["items"]] == [baseline.id]
    url = f"{api}/{current.id}/compare"
    for candidate_id, status in [(foreign.id, 404), (pending.id, 409), (current.id, 400)]:
        assert client.get(url, headers=headers, params={"baseline_id": candidate_id}).status_code == status
    response = client.get(url, headers=headers, params={"baseline_id": baseline.id})
    comparison = response.json()["data"]
    assert comparison["environment_relation"] == "different"
    assert comparison["counts"] == {
        "regression": 1, "recovered": 1, "still_failing": 1, "still_passing": 1, "one_sided": 3,
    }
    assert comparison["unmatched_results"] == {"baseline": 1, "current": 0}
    indexed = {row["case_id"]: row for row in comparison["cases"]}
    assert indexed[1]["case_name"] == "新名称"
    assert indexed[1]["current"]["status_code"] == 503
    assert indexed[3]["current"]["error_kind"] == "timeout"
    assert indexed[5]["current"]["status"] == "no_result"
    assert indexed[6]["current"]["status"] == "not_in_scope"
    assert indexed[7]["baseline"]["status"] == "no_result"
    assert "stored-token" not in response.text


def test_replay_rejects_unavailable_case_and_stale_named_environment(client, monkeypatch):
    headers, path, cases = prepare(client)
    env = {"name": "博客测试", "base_url": "http://127.0.0.1:9"}
    environment_id = client.post(f"{path}/environments", headers=headers, json=env).json()["data"]["id"]
    factory = app.dependency_overrides[base.get_db]
    monkeypatch.setattr(base, "SessionLocal", lambda: next(factory()))
    monkeypatch.setattr(tasks.execute_batch, "delay", lambda _: SimpleNamespace(id="task"))

    def execute(*args, **kwargs):
        return {"status": "failed", "status_code": 500, "duration_ms": 1,
                "request": {}, "response": {}, "assertions": [], "error_message": "", "extracted": {}}

    monkeypatch.setattr(tasks, "execute_case", execute)
    response = client.post(f"{path}/cases/run-async", headers=headers, params={"environment_id": environment_id})
    original_id = response.json()["data"]["id"]
    assert tasks._run_batch(original_id)["ok"]
    replay_path = f"/api/v1/batch-runs/{original_id}/replay"
    case_path = f"/api/v1/cases/{cases[0]['id']}"
    client.put(case_path, headers=headers, json={"enabled": False})
    response = client.post(replay_path, headers=headers, json={"confirmed": True})
    assert response.status_code == 400 and "停用" in response.json()["message"]
    client.put(case_path, headers=headers, json={"enabled": True})
    client.put(f"{path}/environments/{environment_id}", headers=headers, json={**env, "base_url": "http://127.0.0.1:10"})
    response = client.post(replay_path, headers=headers, json={"confirmed": True})
    assert response.status_code == 409 and "执行环境已修改" in response.json()["message"]

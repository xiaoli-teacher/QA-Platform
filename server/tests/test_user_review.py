from sqlalchemy import select

from app.db.base import get_db
from app.main import app
from app.models.project import Project
from app.models.run_record import RunRecord
from app.models.user import User
from app.models.env_var import EnvVar
from app.core.exceptions import BizError
from app.services.batch_execution import stage_batch
from app.services.environments import load_variables
import pytest
from .conftest import register_and_login


def headers(client, name, *, admin=False):
    data = register_and_login(client, json={"username": name, "password": "test123"}, admin=admin).json()["data"]
    return {"Authorization": f"Bearer {data['access_token']}"}


def test_only_admin_reviews_and_revocation_invalidates_existing_sessions(client):
    admin = headers(client, "review_admin", admin=True)
    member = headers(client, "review_member")
    credentials = {"username": "applicant", "password": "test123"}
    assert client.post("/api/v1/auth/register", json=credentials).status_code == 200
    assert client.get("/api/v1/admin/users", headers=member).status_code == 403
    row = client.get("/api/v1/admin/users", headers=admin).json()["data"]["items"][0]
    url = f"/api/v1/admin/users/{row['id']}/review"
    decision = {"decision": "approve", "version": row["version"]}
    assert client.patch(url, headers=member, json=decision).status_code == 403
    response = client.patch(url, headers=admin, json=decision)
    assert response.status_code == 200
    assert response.json()["data"]["is_admin"] is False
    assert client.patch(url, headers=admin, json=decision).status_code == 409
    token = client.post("/api/v1/auth/login", json=credentials).json()["data"]["access_token"]
    session = {"Authorization": f"Bearer {token}"}
    assert client.get("/api/v1/auth/me", headers=session).status_code == 200
    row = response.json()["data"]
    suspended = client.patch(url, headers=admin, json={"decision": "suspend", "version": row["version"]}).json()["data"]
    assert client.get("/api/v1/auth/me", headers=session).status_code == 403
    assert client.post("/api/v1/auth/login", json=credentials).status_code == 403
    assert client.patch(url, headers=admin, json={"decision": "approve", "version": suspended["version"]}).status_code == 200
    assert client.get("/api/v1/auth/me", headers=session).status_code == 401
    assert client.post("/api/v1/auth/login", json=credentials).status_code == 200
    own = client.get("/api/v1/auth/me", headers=admin).json()["data"]
    assert client.patch(f"/api/v1/admin/users/{own['id']}/review", headers=admin,
                        json={"decision": "suspend", "version": 0}).status_code == 409


def test_rejected_accounts_do_not_receive_tokens(client):
    admin = headers(client, "reject_admin", admin=True)
    credentials = {"username": "rejected_user", "password": "test123"}
    client.post("/api/v1/auth/register", json=credentials)
    row = client.get("/api/v1/admin/users", headers=admin).json()["data"]["items"][0]
    response = client.patch(f"/api/v1/admin/users/{row['id']}/review", headers=admin,
                            json={"decision": "reject", "version": row["version"], "note": "用途尚未说明"})
    assert response.status_code == 200
    assert response.json()["data"]["review_note"] == "用途尚未说明"
    assert response.json()["data"]["reviewed_by"]
    response = client.post("/api/v1/auth/login", json=credentials)
    assert response.status_code == 403 and "access_token" not in response.text


def test_project_queries_writes_statistics_and_records_are_scoped_to_owner(client):
    admin = headers(client, "scope_admin", admin=True)
    owners = [headers(client, "owner_one"), headers(client, "owner_two")]
    projects, cases = [], []
    for index, auth in enumerate(owners):
        project = client.post("/api/v1/projects", headers=auth, json={"name": f"Project {index}"}).json()["data"]
        projects.append(project)
        case = client.post(f"/api/v1/projects/{project['id']}/cases", headers=auth,
                           json={"name": f"Case {index}", "url": "/health"}).json()["data"]
        cases.append(case)
    auth = owners[1]
    assert [p["id"] for p in client.get("/api/v1/projects", headers=auth).json()["data"]] == [projects[1]["id"]]
    assert len(client.get("/api/v1/projects", headers=admin).json()["data"]) == 2
    foreign = projects[0]["id"]
    for method, url, payload in [
        ("get", f"/api/v1/projects/{foreign}/cases", None),
        ("get", f"/api/v1/cases/{cases[0]['id']}", None),
        ("put", f"/api/v1/cases/{cases[0]['id']}", {"name": "forbidden"}),
        ("delete", f"/api/v1/projects/{foreign}", None),
        ("post", f"/api/v1/projects/{foreign}/cases/bulk-disable", None),
    ]:
        options = {"headers": auth}
        if payload is not None:
            options["json"] = payload
        assert getattr(client, method)(url, **options).status_code == 404, url
    generator = app.dependency_overrides[get_db]()
    db = next(generator)
    try:
        for index in range(2):
            db.add(RunRecord(project_id=projects[index]["id"], case_id=cases[index]["id"],
                             case_name=cases[index]["name"], status="failed"))
        db.commit()
    finally:
        generator.close()
    overview = client.get("/api/v1/stats/overview", headers=auth).json()["data"]
    assert overview["total_cases"] == 1 and overview["total_runs"] == 1
    ranking = client.get("/api/v1/stats/case-ranking", headers=auth).json()["data"]
    assert [row["case_id"] for row in ranking] == [cases[1]["id"]]
    assert client.get(f"/api/v1/projects/{foreign}/records", headers=auth).json()["data"]["items"] == []
    assert client.post("/api/v1/env-vars", headers=auth,
                       json={"project_id": 0, "name": "forbidden_global", "value": "private"}).status_code == 403


def test_local_admin_bootstrap_never_promotes_public_registrations(client):
    from manage_admin import grant_admin

    client.post("/api/v1/auth/register", json={"username": "local_owner", "password": "test123"})
    generator = app.dependency_overrides[get_db]()
    db = next(generator)
    try:
        user = db.scalar(select(User).where(User.username == "local_owner"))
        assert user.approval_status == "pending" and not user.is_admin
        db.add(Project(name="Legacy project", owner_id=0))
        db.commit()
        grant_admin(db, "local_owner")
        assert user.is_admin and user.approval_status == "approved"
        assert db.scalar(select(Project.owner_id)) == user.id
    finally:
        generator.close()


def test_background_execution_does_not_inject_admin_globals_and_stops_for_disabled_owner(client):
    member = headers(client, "background_owner")
    project = client.post("/api/v1/projects", headers=member, json={"name": "Member background"}).json()["data"]
    generator = app.dependency_overrides[get_db]()
    db = next(generator)
    try:
        db.add_all([EnvVar(project_id=0, name="admin_secret", value="private-admin-value"),
                    EnvVar(project_id=project["id"], name="member_value", value="own-value")])
        db.commit()
        assert load_variables(db, project["id"]) == {"member_value": "own-value"}
        owner = db.get(User, project["owner_id"])
        owner.is_active = False
        db.commit()
        with pytest.raises(BizError, match="所有者账号当前不可用"):
            stage_batch(db, project["id"], "Stopped scheduled execution", trigger="scheduled")
    finally:
        generator.close()


def test_new_installation_can_create_only_one_admin_locally(client):
    from manage_admin import grant_admin
    generator = app.dependency_overrides[get_db]()
    db = next(generator)
    try:
        user = grant_admin(db, "initial_owner", "InitialOwnerPassword123", create=True)
        assert user.is_admin and user.approval_status == "approved"
        with pytest.raises(ValueError, match="已存在其他管理员"):
            grant_admin(db, "second_owner", "SecondOwnerPassword123", create=True)
        assert db.scalar(select(User.id).where(User.username == "second_owner")) is None
    finally:
        generator.close()


def test_local_password_recovery_does_not_grant_admin_or_bypass_review(client):
    from manage_admin import reset_password
    client.post("/api/v1/auth/register", json={"username": "recover_member", "password": "test123"})
    generator = app.dependency_overrides[get_db]()
    db = next(generator)
    try:
        user = reset_password(db, "recover_member", "RecoveredMemberPassword123")
        assert not user.is_admin and user.approval_status == "pending"
    finally:
        generator.close()
    assert client.post("/api/v1/auth/login", json={"username": "recover_member", "password": "RecoveredMemberPassword123"}).status_code == 403


def test_revoking_owner_stops_an_active_batch_before_the_next_case(client, monkeypatch):
    from app.models.batch_run import BatchRun
    from worker import tasks
    from .test_batch_async import _patch_session_to_test_db
    member = headers(client, "active_owner")
    project = client.post("/api/v1/projects", headers=member, json={"name": "Active member batch"}).json()["data"]
    for index in range(2):
        assert client.post(f"/api/v1/projects/{project['id']}/cases", headers=member,
                           json={"name": f"Step {index}", "url": "/health", "sort": index}).status_code == 200
    generator = app.dependency_overrides[get_db]()
    db = next(generator)
    try:
        batch = stage_batch(db, project["id"], "Active batch", trigger="manual")
        db.commit()
        batch_id = batch.id
    finally:
        generator.close()
    _patch_session_to_test_db(client, monkeypatch)
    calls = []
    def execute(case, **kwargs):
        calls.append(case["id"])
        generator = app.dependency_overrides[get_db]()
        database = next(generator)
        try:
            database.get(User, project["owner_id"]).is_active = False
            database.commit()
        finally:
            generator.close()
        return {"status": "success", "status_code": 200, "duration_ms": 1,
                "request": {}, "response": {}, "assertions": [], "extracted": {}, "error_message": ""}
    monkeypatch.setattr(tasks, "execute_case", execute)
    tasks._run_batch(batch_id)
    assert len(calls) == 1
    generator = app.dependency_overrides[get_db]()
    database = next(generator)
    try:
        assert database.get(BatchRun, batch_id).status == "error"
    finally:
        generator.close()

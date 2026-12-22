from copy import deepcopy
import json
import socket
import time
import httpx

from pydantic import ValidationError
import pytest

from app.core.config import Settings
from app.core.config import settings
from app.db.base import get_db
from app.main import app
from manage_admin import grant_admin
from check_env import describe_database
from app.services.execution_process import execution_environment
from app.services.redaction import redact
from app.services.script_runner import PlatformAPI, run_script
from app.services.target_policy import check_target
from .conftest import register_and_login


def test_database_diagnostics_do_not_echo_credentials_or_query_parameters():
    summary = describe_database("mysql+pymysql://private-user:private-password@localhost/qa_test?token=private-token")
    assert "mysql+pymysql" in summary and "localhost" in summary
    for secret in ("private-user", "private-password", "private-token", "token="):
        assert secret not in summary
    assert "private-path" not in describe_database("sqlite:///private-path/database.db")
    assert "private-value" not in describe_database("private-value")


def production(**changes):
    values = {"ENV": "prod", "SECRET_KEY": "test-only-signing-value-" + "x" * 40,
              "DATABASE_URL": "mysql+pymysql://qa:test-only-password@localhost/qa_test",
              "REDIS_URL": "redis://:test-only-password@localhost:6379/0",
              "CORS_ORIGINS": "https://qa.example.test", "ALLOWED_TEST_TARGETS": "https://target.example.test"}
    return Settings(_env_file=None, **(values | changes))


def test_production_config_rejects_unsafe_defaults_without_echoing_secrets():
    assert production().ENV == "prod"
    for changes in ({"SECRET_KEY": "dev-secret"}, {"DATABASE_URL": "sqlite://"},
                    {"REDIS_URL": "redis://localhost:6379/0"}, {"CORS_ORIGINS": "*"},
                    {"ALLOWED_TEST_TARGETS": ""}):
        with pytest.raises(ValidationError) as error:
            production(**changes)
        assert "input_value" not in str(error.value)
        assert "test-only-password" not in str(error.value)


def test_target_origins_are_exact_and_metadata_addresses_are_rejected(monkeypatch):
    addresses = ["10.10.0.8"]
    monkeypatch.setattr(socket, "getaddrinfo", lambda *args, **kwargs:
                        [(socket.AF_INET, socket.SOCK_STREAM, 6, "", (address, 443)) for address in addresses])
    check_target("https://target.example.test/api/items", "https://target.example.test")
    with pytest.raises(ValueError):
        check_target("https://target.example.test.attacker.test/", "https://target.example.test")
    with pytest.raises(ValueError):
        check_target("https://target.example.test:444/", "https://target.example.test")
    with pytest.raises(ValueError):
        check_target("https://user:password@target.example.test/", "https://target.example.test")
    addresses[:] = ["169.254.169.254"]
    with pytest.raises(ValueError, match="云元数据"):
        check_target("https://target.example.test/", "https://target.example.test")


def test_code_processes_do_not_inherit_service_credentials(monkeypatch):
    monkeypatch.setenv("SECRET_KEY", "server-secret-must-not-leak")
    monkeypatch.setenv("LLM_API_KEY", "model-secret-must-not-leak")
    monkeypatch.setenv("DATABASE_URL", "private-database-url")
    assert not {"SECRET_KEY", "LLM_API_KEY", "DATABASE_URL"} & execution_environment().keys()
    result = run_script("import os\nRESULT = [os.getenv(k) for k in ('SECRET_KEY', 'LLM_API_KEY', 'DATABASE_URL')]", PlatformAPI())
    assert result["status"] == "success", result
    assert result["result"] == [None, None, None]


def test_redirects_cannot_escape_the_allowed_target(monkeypatch):
    monkeypatch.setattr(socket, "getaddrinfo", lambda *args, **kwargs:
                        [(socket.AF_INET, socket.SOCK_STREAM, 6, "", ("10.10.0.8", 443))])
    calls = []
    def response(request):
        calls.append(str(request.url))
        return httpx.Response(302, headers={"location": "https://other.example.test/private"})
    original = httpx.Client
    monkeypatch.setattr(httpx, "Client", lambda **kwargs: original(transport=httpx.MockTransport(response), **kwargs))
    with pytest.raises(ValueError, match="允许列表"):
        PlatformAPI(allowed_targets="https://target.example.test").http("https://target.example.test/start")
    assert calls == ["https://target.example.test/start"]


def test_script_timeout_stops_execution_and_output_is_bounded(tmp_path):
    target = tmp_path / "heartbeat.txt"
    code = f"import time\nwhile True:\n    with open({str(target)!r}, 'w') as f: f.write(str(time.time_ns()))\n    time.sleep(0.02)"
    result = run_script(code, PlatformAPI(), timeout=2)
    assert result["status"] == "error" and "超时" in result["error"]
    assert target.exists()
    previous = target.read_text()
    time.sleep(0.15)
    assert target.read_text() == previous
    result = run_script("print('x' * (2 * 1024 * 1024))", PlatformAPI())
    assert result["status"] == "error" and "输出超过" in result["error"]


def test_approved_non_admin_cannot_execute_python(client):
    data = register_and_login(client, json={"username": "code_member", "password": "test123"}, admin=False).json()["data"]
    headers = {"Authorization": f"Bearer {data['access_token']}"}
    for url, payload in [("/api/v1/unit-tests/debug", {"code": "assert True"}),
                         ("/api/v1/unit-tests/1/run", {}), ("/api/v1/scripts/1/run", {})]:
        assert client.post(url, json=payload, headers=headers).status_code == 403
    assert client.get("/api/v1/ops/deployment-check", headers=headers).status_code == 403


def test_redaction_masks_snapshots_and_assertions_without_changing_execution_values():
    value = {"request": {"headers": {"Authorization": "Bearer private-token-value", "Cookie": "sid=private-session"},
                         "url": "https://target.test/a?token=private-query-value&page=2",
                         "body": json.dumps({"password": "private-password", "quantity": 0})},
             "response": {"json": {"token": "private-token-value", "ok": True}},
             "assertions": [{"actual": "private-token-value", "passed": True}]}
    previous = deepcopy(value)
    masked = redact(value)
    assert value == previous
    serialized = json.dumps(masked)
    for secret in ("private-token-value", "private-session", "private-query-value", "private-password"):
        assert secret not in serialized
    assert masked["assertions"][0]["passed"] is True
    assert json.loads(masked["request"]["body"])["quantity"] == 0


def test_legacy_admin_password_must_be_upgraded_before_production_login(client, monkeypatch):
    credentials = {"username": "legacy_admin", "password": "test123"}
    register_and_login(client, json=credentials)
    monkeypatch.setattr(settings, "ENV", "prod")
    response = client.post("/api/v1/auth/login", json=credentials)
    assert response.status_code == 403 and "密码不符合" in response.json()["message"]
    generator = app.dependency_overrides[get_db]()
    db = next(generator)
    try:
        grant_admin(db, "legacy_admin", "UpgradedPassword123")
    finally:
        generator.close()
    assert client.post("/api/v1/auth/login", json={**credentials, "password": "UpgradedPassword123"}).status_code == 200

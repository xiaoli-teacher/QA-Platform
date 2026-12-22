"""认证接口测试：注册 / 登录 / me / 改密码 / 异常分支。"""
import pytest
from .conftest import register_and_login


@pytest.fixture()
def alice(client):
    """注册一个测试用户并返回 (headers, user)。"""
    resp = register_and_login(client, admin=False,
        json={"username": "alice", "password": "secret123", "nickname": "爱丽丝"},
    )
    body = resp.json()
    assert body["code"] == 0, body
    token = body["data"]["access_token"]
    return {"Authorization": f"Bearer {token}"}, body["data"]["user"]


def test_approved_user_fields(alice):
    _, user = alice
    assert user["username"] == "alice"
    assert user["nickname"] == "爱丽丝"
    assert "password" not in str(user)  # 任何字段都不该泄露密码


def test_registration_requires_review_without_issuing_token(client):
    credentials = {"username": "pending_user", "password": "test123"}
    response = client.post("/api/v1/auth/register", json=credentials)
    assert response.status_code == 200
    assert response.json()["data"] == {"username": "pending_user", "approval_status": "pending"}
    assert "access_token" not in response.text
    assert client.post("/api/v1/auth/login", json=credentials).status_code == 403
    assert client.get("/api/v1/projects").status_code == 401
    assert client.post("/api/v1/auth/register", json={**credentials, "username": "role_injection", "is_admin": True}).status_code == 422


def test_login_and_me(client, alice):
    resp = client.post("/api/v1/auth/login", json={"username": "alice", "password": "secret123"})
    body = resp.json()
    assert body["code"] == 0
    token = body["data"]["access_token"]

    resp = client.get("/api/v1/auth/me", headers={"Authorization": f"Bearer {token}"})
    assert resp.json()["data"]["username"] == "alice"


def test_register_duplicate_username(client, alice):
    resp = client.post("/api/v1/auth/register", json={"username": "alice", "password": "x" * 6})
    assert resp.status_code == 400
    assert resp.json()["message"] == "用户名已存在"


def test_register_invalid_username(client):
    resp = client.post("/api/v1/auth/register", json={"username": "a b!", "password": "x" * 6})
    assert resp.status_code == 422
    body = resp.json()
    assert body["code"] == 422 and "参数校验失败" in body["message"]


def test_register_short_password(client):
    resp = client.post("/api/v1/auth/register", json={"username": "bob", "password": "123"})
    assert resp.status_code == 422
    assert all("input" not in error for error in resp.json()["data"])


def test_login_wrong_password(client, alice):
    resp = client.post("/api/v1/auth/login", json={"username": "alice", "password": "wrong!!!"})
    assert resp.status_code == 401
    assert resp.json()["message"] == "用户名或密码错误"


def test_me_without_token(client):
    resp = client.get("/api/v1/auth/me")
    assert resp.status_code == 401
    assert resp.json()["message"] == "请先登录（缺少凭证）"


def test_me_with_garbage_token(client):
    resp = client.get("/api/v1/auth/me", headers={"Authorization": "Bearer abc.def.ghi"})
    assert resp.status_code == 401
    assert "无效" in resp.json()["message"]


def test_change_password_flow(client, alice):
    headers, _ = alice
    # 原密码错误
    resp = client.put(
        "/api/v1/auth/password",
        json={"old_password": "nope", "new_password": "newpass123"},
        headers=headers,
    )
    assert resp.status_code == 400

    # 改成功后旧密码失效、新密码可登录
    resp = client.put(
        "/api/v1/auth/password",
        json={"old_password": "secret123", "new_password": "newpass123"},
        headers=headers,
    )
    assert resp.json()["code"] == 0

    assert client.get("/api/v1/auth/me", headers=headers).status_code == 401

    resp = client.post("/api/v1/auth/login", json={"username": "alice", "password": "secret123"})
    assert resp.status_code == 401
    resp = client.post("/api/v1/auth/login", json={"username": "alice", "password": "newpass123"})
    assert resp.json()["code"] == 0


def test_health(client):
    resp = client.get("/health")
    assert resp.status_code == 200
    assert resp.json()["status"] == "ok"

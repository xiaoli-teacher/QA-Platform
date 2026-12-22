"""pytest 公共夹具：用 SQLite 内存库替换业务库，测试不污染开发数据。"""
import os
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

import pytest
from fastapi.testclient import TestClient
from sqlalchemy import create_engine
from sqlalchemy.orm import sessionmaker
from sqlalchemy.pool import StaticPool

from app.core.config import settings
from app.db.base import Base, get_db
from app.main import app

TEST_DB_URL = "sqlite://"


@pytest.fixture(autouse=True)
def local_test_connections_bypass_proxy(monkeypatch):
    # 本地测试服务直连，避免继承系统代理后被转发到外部服务。
    for name in ("NO_PROXY", "no_proxy"):
        monkeypatch.setenv(name, ",".join(filter(None, (os.environ.get(name), "127.0.0.1,localhost,::1"))))


@pytest.fixture()
def client(monkeypatch):
    # test 模式跳过开发建表与生产出口规则，测试不触碰开发库。
    monkeypatch.setattr(settings, "ENV", "test")

    engine = create_engine(
        TEST_DB_URL,
        connect_args={"check_same_thread": False},
        poolclass=StaticPool,
    )
    TestingSession = sessionmaker(bind=engine, autoflush=False, expire_on_commit=False)
    Base.metadata.create_all(engine)

    def _override_get_db():
        db = TestingSession()
        try:
            yield db
        finally:
            db.close()

    app.dependency_overrides[get_db] = _override_get_db
    with TestClient(app) as c:
        yield c
    app.dependency_overrides.clear()


def register_and_login(client, *, json, admin=True):
    """Explicitly approve integration-test fixtures; production registration remains pending."""
    from sqlalchemy import select
    from app.models.user import User

    response = client.post("/api/v1/auth/register", json=json)
    assert response.status_code in (200, 400), response.text
    database = app.dependency_overrides[get_db]()
    db = next(database)
    try:
        user = db.scalar(select(User).where(User.username == json["username"]))
        assert user is not None
        user.approval_status, user.is_admin = "approved", admin
        db.commit()
    finally:
        database.close()
    return client.post("/api/v1/auth/login", json={"username": json["username"], "password": json["password"]})

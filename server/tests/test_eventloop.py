"""P0 回归测试：LLM 生成期间事件循环不得被阻塞。

历史 bug：create_doc_import 是 async 路由，却同步调用 httpx.chat()，
LLM 生成几十秒~几分钟内整个事件循环被占满，项目列表/登录等所有接口排队，
前端表现为"一切屏整个项目就 G 了"。修复后 LLM 调用走 asyncio.to_thread，
本测试用并发请求守住这条底线。
"""
from .conftest import register_and_login
import asyncio
import json
import sys
import threading
import time
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

from app.models.project import Project

POINTS = {
    "points": [{
        "module": "登录模块", "title": "登录成功",
        "precondition": "-", "steps": ["输入账号密码", "登录"], "expected": "200",
        "priority": "P0",
        "api": {"method": "POST", "url": "/login", "body": None},
    }]
}


def _token(client):
    username = "eventloopuser"
    r = register_and_login(client, json={"username": username, "password": "test123"})
    if r.status_code not in (200, 201):
        r = client.post("/api/v1/auth/login", json={"username": username, "password": "test123"})
    return r.json()["data"]["access_token"]


def test_llm_call_does_not_block_event_loop(client, monkeypatch):
    from app.services import llm as llm_mod
    from app.api.v1 import doc_import as mod
    from app.db.base import get_db

    started = threading.Event()

    def fake_chat(*a, **kw):
        started.set()
        time.sleep(1.2)
        return json.dumps(POINTS, ensure_ascii=False)

    monkeypatch.setattr(mod, "llm_configured", lambda: True)
    monkeypatch.setattr(llm_mod, "chat", fake_chat)
    # achat 内部用 to_thread 调 chat；这里 patch mod 的 achat 保持真实并发行为
    async def fake_achat(*a, **kw):
        return await asyncio.to_thread(fake_chat)
    monkeypatch.setattr(mod, "achat", fake_achat)

    token = _token(client)
    h = {"Authorization": f"Bearer {token}"}
    dbs = next(client.app.dependency_overrides[get_db]())
    dbs.add(Project(name="阻塞测试项目", base_url="http://x"))
    dbs.commit()
    dbs.close()

    result = {}

    def slow_import():
        result["import"] = client.post(
            "/api/v1/projects/1/doc-imports/text",
            json={"text": "登录模块：账号密码登录"}, headers=h,
        )

    t = threading.Thread(target=slow_import, daemon=True)
    t.start()
    assert started.wait(timeout=3), "慢速 LLM 调用没有启动"

    t0 = time.monotonic()
    resp = client.get("/api/v1/projects", headers=h)
    elapsed = time.monotonic() - t0

    assert resp.json()["code"] == 0
    assert elapsed < 0.8, f"LLM 生成期间 /projects 被阻塞 {elapsed:.2f}s，事件循环仍被占满"
    t.join(timeout=5)
    assert result["import"].json()["code"] == 0

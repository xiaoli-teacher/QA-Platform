"""P6 策划案导入：文档解析 + LLM mock 全链路 + 转用例草稿。"""
from .conftest import register_and_login
import io
import json
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

from app.db.base import get_db
from app.main import app
from app.models.project import Project

POINTS = {
    "points": [
        {
            "module": "登录模块",
            "title": "正确账号密码登录成功",
            "precondition": "已注册账号",
            "steps": ["输入账号", "输入密码", "点击登录"],
            "expected": "返回 200 且含 token",
            "priority": "P0",
            "api": {"method": "POST", "url": "/login", "body": {"username": "u", "password": "p"}},
        },
        {
            "module": "登录模块",
            "title": "密码错误登录失败",
            "precondition": "已注册账号",
            "steps": ["输入账号", "输入错误密码"],
            "expected": "返回 401",
            "priority": "P0",
            "api": {"method": "POST", "url": "/login", "body": {"username": "u", "password": "wrong"}},
        },
        {
            "module": "抽奖模块",
            "title": "纯功能测试点：十连抽概率展示正确",
            "precondition": "账号有 10 次抽奖机会",
            "steps": ["进入抽奖页", "点击十连抽"],
            "expected": "结果分布与配置概率一致",
            "priority": "P1",
        },
    ]
}


def _token(client, username="docimportuser"):
    r = register_and_login(client, json={"username": username, "password": "test123"})
    if r.status_code not in (200, 201):
        r = client.post("/api/v1/auth/login", json={"username": username, "password": "test123"})
    return r.json()["data"]["access_token"]


def _db(client):
    return next(app.dependency_overrides[get_db]())


def _set_mock_reply(monkeypatch, reply_text):
    """替换 LLM 异步调用为固定返回（含 llm.py 与 doc_import.py 两处引用）。"""
    async def fake_achat(*a, **kw):
        return reply_text

    from app.services import llm as llm_mod
    from app.api.v1 import doc_import as mod

    monkeypatch.setattr(llm_mod, "llm_configured", lambda: True)
    monkeypatch.setattr(llm_mod, "achat", fake_achat)
    monkeypatch.setattr(mod, "achat", fake_achat)
    monkeypatch.setattr(mod, "llm_configured", lambda: True)


def _mock_llm(monkeypatch):
    """替换 LLM 调用为固定返回，隔离真实 API。"""
    _set_mock_reply(monkeypatch, json.dumps(POINTS, ensure_ascii=False))


def test_doc_import_full_flow(client, monkeypatch):
    _mock_llm(monkeypatch)
    token = _token(client)
    h = {"Authorization": f"Bearer {token}"}
    db = _db(client)
    p = Project(name="导入项目", base_url="http://x")
    db.add(p)
    db.commit()
    db.refresh(p)

    # 上传 md 文档
    md = io.BytesIO("# 登录模块\n\n支持账号密码登录。\n\n# 抽奖模块\n\n十连抽概率 5 星 1.6%。".encode())
    md.name = "策划案.md"
    r = client.post(f"/api/v1/projects/{p.id}/doc-imports", files={"file": md}, headers=h)
    assert r.json()["code"] == 0, r.json()
    rec = r.json()["data"]
    assert rec["point_count"] == 3
    assert rec["points"][0]["api"]["method"] == "POST"

    # 列表 / 详情
    lst = client.get(f"/api/v1/projects/{p.id}/doc-imports", headers=h).json()["data"]
    assert len(lst) == 1
    detail = client.get(f"/api/v1/doc-imports/{rec['id']}", headers=h).json()["data"]
    assert "登录模块" in detail["content"]

    # 转用例：勾选 0/1（带 api）与 2（不带 api，应进 skipped）
    r = client.post(f"/api/v1/doc-imports/{rec['id']}/convert", json={"indices": [0, 1, 2]}, headers=h)
    d = r.json()["data"]
    assert d["created"] == 2
    assert len(d["skipped"]) == 1 and d["skipped"][0]["index"] == 2

    # 草稿在用例列表可见且 enabled=False
    cases = client.get(f"/api/v1/projects/{p.id}/cases", headers=h).json()["data"]
    drafts = [c for c in cases if c["name"].startswith("[登录模块]")]
    assert len(drafts) == 2
    assert all(c["enabled"] is False for c in drafts)
    assert drafts[0]["body_type"] == "json"
    assert drafts[0]["assertions"][0]["type"] == "status_code"

    # 坏 JSON -> 明确报错
    _set_mock_reply(monkeypatch, "这不是 JSON")
    md2 = io.BytesIO("内容".encode())
    md2.name = "b.md"
    r = client.post(f"/api/v1/projects/{p.id}/doc-imports", files={"file": md2}, headers=h)
    assert r.json()["code"] != 0

    # 删除
    r = client.delete(f"/api/v1/doc-imports/{rec['id']}", headers=h)
    assert r.json()["code"] == 0


def test_convert_enable_and_points_edit(client, monkeypatch):
    """转换后直接启用 + 测试点人工编辑（完成/备注）保存。"""
    _mock_llm(monkeypatch)
    token = _token(client, username="docedituser")
    h = {"Authorization": f"Bearer {token}"}
    db = _db(client)
    p = Project(name="编辑项目", base_url="http://x")
    db.add(p)
    db.commit()
    db.refresh(p)

    r = client.post(f"/api/v1/projects/{p.id}/doc-imports/text",
                    json={"text": "登录模块：账号密码登录。"}, headers=h)
    rec = r.json()["data"]

    # 编辑：标记完成 + 备注
    points = [dict(pt) for pt in rec["points"]]
    points[0]["done"] = True
    points[0]["note"] = "已跑一遍，缺陷 #12"
    r = client.put(f"/api/v1/doc-imports/{rec['id']}/points", json={"points": points}, headers=h)
    assert r.json()["code"] == 0, r.json()

    detail = client.get(f"/api/v1/doc-imports/{rec['id']}", headers=h).json()["data"]
    assert detail["points"][0]["done"] is True
    assert detail["points"][0]["note"] == "已跑一遍，缺陷 #12"

    # 转换 + 直接启用
    with_api = [i for i, pt in enumerate(detail["points"]) if pt.get("api")]
    r = client.post(f"/api/v1/doc-imports/{rec['id']}/convert",
                    json={"indices": with_api, "enable": True}, headers=h)
    assert r.json()["code"] == 0
    assert r.json()["data"]["created"] == 2

    cases = client.get(f"/api/v1/projects/{p.id}/cases", headers=h).json()["data"]
    drafts = [c for c in cases if c["name"].startswith("[登录模块]")]
    assert all(c["enabled"] is True for c in drafts)

    # 一键启用接口：先造一条停用草稿再启用
    r = client.post(f"/api/v1/projects/{p.id}/cases", json={
        "name": "手工草稿", "method": "GET", "url": "/x", "enabled": False,
    }, headers=h)
    assert r.json()["code"] == 0
    r = client.post(f"/api/v1/projects/{p.id}/cases/bulk-enable", headers=h)
    assert r.json()["code"] == 0
    cases = client.get(f"/api/v1/projects/{p.id}/cases", headers=h).json()["data"]
    assert all(c["enabled"] is True for c in cases)

    # 一键停用接口：全部停用后应无启用用例
    r = client.post(f"/api/v1/projects/{p.id}/cases/bulk-disable", headers=h)
    assert r.json()["code"] == 0
    assert r.json()["data"]["disabled"] >= 1
    cases = client.get(f"/api/v1/projects/{p.id}/cases", headers=h).json()["data"]
    assert all(c["enabled"] is False for c in cases)


def test_doc_import_text_json_no_422(client, monkeypatch):
    """粘贴文本走纯 JSON 接口：单独调试不该再出现 file 的 422 校验坑。"""
    _mock_llm(monkeypatch)
    token = _token(client, username="docimportuser2")
    h = {"Authorization": f"Bearer {token}"}
    db = _db(client)
    p = Project(name="文本导入项目", base_url="http://x")
    db.add(p)
    db.commit()
    db.refresh(p)

    r = client.post(
        f"/api/v1/projects/{p.id}/doc-imports/text",
        json={"text": "# 登录模块\n\n账号密码登录。"},
        headers=h,
    )
    assert r.status_code == 200, r.text
    assert r.json()["code"] == 0, r.json()
    assert r.json()["data"]["point_count"] == 3
    assert r.json()["data"]["filename"] == "粘贴文本"

    # 空文本明确报错，不再误触发 UploadFile 校验
    r = client.post(f"/api/v1/projects/{p.id}/doc-imports/text", json={"text": "   "}, headers=h)
    assert r.json()["code"] != 0

"""LLM 排障相关：思考开关、推理内容兜底、超时友好提示、自检接口。"""
from .conftest import register_and_login
import json
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

import httpx

from app.core.config import settings
from app.core.exceptions import BizError
from app.db.base import get_db
from app.main import app
from app.models.project import Project
from app.services import llm as llm_mod


def _token(client, username="llmprobe"):
    r = register_and_login(client, json={"username": username, "password": "test123"})
    if r.status_code not in (200, 201):
        r = client.post("/api/v1/auth/login", json={"username": username, "password": "test123"})
    return r.json()["data"]["access_token"]


def test_extract_content_reasoning_fallback():
    """推理模型把正文放 reasoning_content 时也能拿到。"""
    assert llm_mod._extract_content(
        {"choices": [{"message": {"reasoning_content": "思考链……", "content": "正文"}}]}
    ) == "正文"
    assert llm_mod._extract_content(
        {"choices": [{"message": {"reasoning": "只有思考", "content": None}}]}
    ) == "只有思考"
    try:
        llm_mod._extract_content({"choices": [{"message": {}}]})
        assert False, "空内容应报错"
    except BizError:
        pass


def test_chat_sends_thinking_off(monkeypatch):
    """LLM_THINKING_OFF=true 时，请求体应带 thinking.disabled。"""
    monkeypatch.setattr(settings, "LLM_API_BASE", "https://example.com/v1")
    monkeypatch.setattr(settings, "LLM_API_KEY", "k")
    monkeypatch.setattr(settings, "LLM_MODEL", "glm-test")
    monkeypatch.setattr(settings, "LLM_THINKING_OFF", True)

    captured = {}

    class _Resp:
        status_code = 200

        def raise_for_status(self):
            pass

        def json(self):
            return {"choices": [{"message": {"content": '{"points":[]}'}}]}

    class _Client:
        def __init__(self, *a, **kw):
            pass

        def __enter__(self):
            return self

        def __exit__(self, *a):
            pass

        def post(self, url, json, headers):
            captured.update(json)
            return _Resp()

    monkeypatch.setattr(llm_mod.httpx, "Client", _Client)
    llm_mod.chat([{"role": "user", "content": "hi"}], json_mode=True)
    assert captured["thinking"] == {"type": "disabled"}
    assert captured["response_format"] == {"type": "json_object"}


def test_chat_read_timeout_friendly(monkeypatch):
    """读超时给出可操作提示，并标记 504。"""
    monkeypatch.setattr(settings, "LLM_API_BASE", "https://example.com/v1")
    monkeypatch.setattr(settings, "LLM_API_KEY", "k")
    monkeypatch.setattr(settings, "LLM_MODEL", "glm-test")

    class _Client:
        def __init__(self, *a, **kw):
            pass

        def __enter__(self):
            return self

        def __exit__(self, *a):
            pass

        def post(self, *a, **kw):
            raise httpx.ReadTimeout("timed out")

    monkeypatch.setattr(llm_mod.httpx, "Client", _Client)
    try:
        llm_mod.chat([{"role": "user", "content": "hi"}], timeout=1)
        assert False, "应抛 BizError"
    except BizError as exc:
        assert "读超时" in exc.message
        assert "LLM_TIMEOUT" in exc.message
        assert exc.http_status == 504


def test_probe_endpoint(client, monkeypatch):
    from app.api.v1 import doc_import as mod

    monkeypatch.setattr(mod, "llm_configured", lambda: True)
    monkeypatch.setattr(mod, "llm_probe", lambda: {
        "ok": True, "model": "glm-test", "elapsed_ms": 123, "reply": "正常",
    })
    token = _token(client)
    h = {"Authorization": f"Bearer {token}"}
    r = client.post("/api/v1/doc-imports/llm-probe", headers=h)
    assert r.status_code == 200
    assert r.json()["data"]["ok"] is True
    assert r.json()["data"]["elapsed_ms"] == 123


def test_llm_status_shows_params(client, monkeypatch):
    from app.api.v1 import doc_import as mod

    monkeypatch.setattr(mod, "llm_configured", lambda: True)
    token = _token(client, username="llmstatus")
    h = {"Authorization": f"Bearer {token}"}
    r = client.get("/api/v1/doc-imports/llm-status", headers=h).json()["data"]
    assert r["configured"] is True
    assert "timeout" in r and "max_chars" in r and "max_points" in r

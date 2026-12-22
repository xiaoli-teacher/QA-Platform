from .conftest import register_and_login
from sqlalchemy import create_engine
from sqlalchemy.orm import Session

from app.models.knowledge import KnowledgeDocument, TestSkill as Skill
from app.services.qa_context import qa_context


def test_qa_api_saves_project_context_and_followups(client, monkeypatch):
    from app.api.v1 import qa

    calls = []

    async def reply(messages):
        calls.append(messages)
        return "验证原路退款。"

    monkeypatch.setattr(qa, "achat", reply)
    credentials = {"username": "qa_reader", "password": "qa_test_password"}
    assert register_and_login(client, json=credentials).status_code == 200
    login = client.post("/api/v1/auth/login", json=credentials).json()
    headers = {"Authorization": f"Bearer {login['data']['access_token']}"}
    project = client.post("/api/v1/projects", json={"name": "订单", "base_url": "https://example.com"},
                          headers=headers).json()["data"]
    base = f"/api/v1/projects/{project['id']}"
    response = client.post(f"{base}/qa-assets/knowledge", headers=headers,
                           json={"title": "退款规则", "content": "订单仅支持原路退款。"})
    assert response.status_code == 200
    first = client.post(f"{base}/qa-runs", headers=headers, json={"question": "如何验证订单退款？"})
    assert first.status_code == 200
    turn = first.json()["data"]
    assert turn["context"]["documents"][0]["title"] == "退款规则"
    second = client.post(f"{base}/qa-runs", headers=headers,
                         json={"question": "补充边界条件", "parent_id": turn["id"]})
    assert second.status_code == 200
    chain = client.get(f"{base}/qa-runs/{second.json()['data']['id']}", headers=headers).json()["data"]
    assert [item["question"] for item in chain] == ["如何验证订单退款？", "补充边界条件"]
    assert any(item["role"] == "assistant" for item in calls[-1])
    assert client.delete(f"{base}/qa-runs/{turn['id']}", headers=headers).status_code == 200
    assert client.get(f"{base}/qa-runs/{turn['id']}", headers=headers).status_code == 404
    remaining = client.get(f"{base}/qa-runs/{chain[-1]['id']}", headers=headers).json()["data"]
    assert len(remaining) == 1
    assert remaining[0]["parent_id"] is None


def test_context_uses_relevant_enabled_assets_from_selected_project():
    engine = create_engine("sqlite://")
    KnowledgeDocument.__table__.create(engine)
    Skill.__table__.create(engine)
    with Session(engine) as db:
        db.add_all([
            KnowledgeDocument(project_id=1, title="退款规则", content="订单仅支持原路退款。"),
            KnowledgeDocument(project_id=1, title="库存", content="库存每日盘点。"),
            KnowledgeDocument(project_id=2, title="退款规则", content="另一项目的退款规则。"),
            KnowledgeDocument(project_id=1, title="旧退款规则", content="停用条目", enabled=False),
            Skill(project_id=1, name="问答模板", task="ask", instructions="列出待确认项。"),
            Skill(project_id=1, name="用例模板", task="generate", instructions="覆盖边界值。"),
        ])
        db.commit()

        context, messages = qa_context(db, 1, "ask", "订单如何退款")
        assert [doc["title"] for doc in context["documents"]] == ["退款规则"]
        assert [skill["name"] for skill in context["skills"]] == ["问答模板"]
        assert "原路退款" in messages[0]["content"]
        assert "另一项目" not in messages[0]["content"]

        context, _ = qa_context(db, 1, "generate", "订单退款")
        assert [skill["name"] for skill in context["skills"]] == ["用例模板"]

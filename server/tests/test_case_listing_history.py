from app.db.base import get_db
from app.models.case import ApiCase
from app.models.run_record import RunRecord

from .test_data_driven import context


def test_case_pages_return_summaries_and_preserve_legacy_detail_lists(client, context):
    headers, base = context
    project_id = int(base.rsplit("/", 1)[1])
    session = next(client.app.dependency_overrides[get_db]())
    cases = [ApiCase(project_id=project_id, name=f"case-{index:02d}", url=f"/items/{index}",
                     sort=index, enabled=index % 2 == 0, body_type="raw", body="large-body" * 1000)
             for index in range(65)]
    session.add_all(cases)
    session.commit()
    endpoint = f"{base}/cases"
    response = client.get(endpoint, headers=headers, params={"page": 2, "page_size": 30})
    assert response.status_code == 200, response.text
    page = response.json()["data"]
    assert page["total"] == 65 and len(page["items"]) == 30 and page["items"][0]["name"] == "case-30"
    assert all("body" not in row and "headers" not in row and "assertions" not in row for row in page["items"])
    detail = client.get(f"/api/v1/cases/{cases[30].id}", headers=headers).json()["data"]
    assert detail["body"] == "large-body" * 1000
    filtered = client.get(endpoint, headers=headers, params={
        "page": 2, "page_size": 2, "keyword": "case-0", "enabled": True,
    }).json()["data"]
    assert filtered["total"] == 5 and [row["name"] for row in filtered["items"]] == ["case-04", "case-06"]
    assert len(client.get(endpoint, headers=headers).json()["data"]) == 65
    summaries = client.get(endpoint, headers=headers, params={"summary": True}).json()["data"]
    assert len(summaries) == 65 and "body" not in summaries[0]
    assert client.get(endpoint, params={"page": 1}).status_code == 401
    assert client.get(endpoint, headers=headers, params={"page": 0}).status_code == 422
    assert client.get(endpoint, headers=headers, params={"page": 1, "page_size": 101}).status_code == 422


def test_rename_and_case_deletion_preserve_history_and_keep_ranking_combined(client, context):
    headers, base = context
    project_id = int(base.rsplit("/", 1)[1])
    case = client.post(f"{base}/cases", headers=headers, json={"name": "原名称", "url": "/items"}).json()["data"]
    session = next(client.app.dependency_overrides[get_db]())
    records = [RunRecord(project_id=project_id, case_id=case["id"], case_name=name, status=status)
               for name, status in [("第一次名称", "failed"), ("第二次名称", "success")]]
    session.add_all(records)
    session.commit()
    assert client.put(f"/api/v1/cases/{case['id']}", headers=headers, json={"name": "最新名称"}).status_code == 200
    ranking_url = "/api/v1/stats/case-ranking"
    row, = client.get(ranking_url, headers=headers, params={"project_id": project_id}).json()["data"]
    assert row["case_name"] == "最新名称" and row["total"] == 2 and row["pass_rate"] == 50
    assert client.delete(f"/api/v1/cases/{case['id']}", headers=headers).status_code == 200
    assert client.get(f"/api/v1/cases/{case['id']}", headers=headers).status_code == 404
    overview = client.get("/api/v1/stats/overview", headers=headers, params={"project_id": project_id}).json()["data"]
    assert overview["total_cases"] == 0 and overview["total_runs"] == 2 and overview["pass_rate"] == 50
    assert client.get(f"{base}/records", headers=headers).json()["data"]["total"] == 2
    assert client.get(f"/api/v1/records/{records[0].id}", headers=headers).status_code == 200
    historical, = client.get(ranking_url, headers=headers, params={"project_id": project_id}).json()["data"]
    assert historical["case_name"] == "第二次名称" and historical["total"] == 2
    assert session.get(ApiCase, case["id"]).archived
    assert client.post(f"{base}/cases/bulk-enable", headers=headers).json()["data"]["enabled"] == 0
    assert client.post(f"/api/v1/cases/{case['id']}/run", headers=headers).status_code == 404
    assert client.post(f"/api/v1/cases/{case['id']}/duplicate", headers=headers).status_code == 404
    assert client.get(f"{base}/cases", headers=headers, params={"summary": True}).json()["data"] == []
    created = client.post(f"{base}/cases", headers=headers, json={"name": "全新用例", "url": "/new"}).json()["data"]
    assert created["id"] != case["id"]


def test_rankings_keep_unlinked_legacy_names_separate_and_limit_in_failure_order(client, context):
    headers, base = context
    project_id = int(base.rsplit("/", 1)[1])
    session = next(client.app.dependency_overrides[get_db]())
    session.add_all([RunRecord(project_id=project_id, case_name=name, status=status)
                     for name, status in [("legacy A", "failed"), ("legacy A", "success"),
                                          ("legacy B", "error"), ("legacy B", "error")]])
    session.commit()
    url = "/api/v1/stats/case-ranking"
    rows = client.get(url, headers=headers, params={"project_id": project_id}).json()["data"]
    assert len(rows) == 2 and rows[0]["case_name"] == "legacy B" and rows[0]["error"] == 2
    assert len(client.get(url, headers=headers, params={"project_id": project_id, "limit": 1}).json()["data"]) == 1

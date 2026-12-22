import json

import pytest

from .test_cases_api import target
from .test_data_driven import context


def test_generated_and_executed_requests_share_json_types_aliases_and_assertions(client, context, target):
    headers, base = context
    project_id = int(base.rsplit("/", 1)[1])
    assert client.put(base, headers=headers, json={"base_url": target}).status_code == 200
    title = '中文 "标题"\\path\nnext line'
    for name, value in [("title", title), ("title_alias", "{{title}}"), ("expected_code", "200"),
                        ("expected_type", "string")]:
        assert client.post("/api/v1/env-vars", headers=headers,
                           json={"project_id": project_id, "name": name, "value": value}).status_code == 200

    rules = [{"type": "extract", "source": "json", "name": name, "path": path}
             for name, path in [("active", '$["meta.data"]["有效"]'), ("optional", '$["meta.data"]["archived_at"]'),
                                ("metadata", '$["meta.data"]'), ("zero", "$.items[0].total")]]
    assert client.post(f"{base}/cases", headers=headers, json={
        "name": "提取各类 JSON 数据", "url": "/response-fields", "sort": 0, "assertions": rules,
    }).status_code == 200
    payload = {
        "name": "验证 JSON 正文", "method": "POST", "url": "/echo", "sort": 1,
        "params": {"quantity": "{{zero}}"}, "body_type": "json",
        "body": json.dumps({"title": "{{title_alias}}", "active": "{{active}}", "optional": "{{optional}}",
                            "metadata": "{{metadata}}", "count": "{{zero}}"}),
        "assertions": [{"type": "status_code", "value": "{{expected_code}}"},
                       {"type": "json", "path": "$.query[0][1]", "value": "{{zero}}"},
                       {"type": "json_schema", "value": {
                           "type": "object", "properties": {"body": {"type": "{{expected_type}}"}}}}],
    }
    case = client.post(f"{base}/cases", headers=headers, json=payload).json()["data"]
    preflight = client.post(f"{base}/cases/preflight", headers=headers).json()["data"]
    assert preflight["issue_count"] == 0 and preflight["dependency_count"] == 4, preflight
    result = client.post(f"{base}/cases/run-all", headers=headers).json()["data"]
    assert result["summary"]["success"] == 2, result
    request = result["results"][1]
    actual = json.loads(request["response"]["json"]["body"])
    assert actual == {"title": title, "active": False, "optional": None,
                      "metadata": {"有效": False, "archived_at": None}, "count": 0}
    assert json.loads(request["request"]["body"]) == actual
    assert request["assertions"][0]["expected"] == "200"
    assert request["assertions"][1]["expected"] == 0

    generated = client.post(f"{base}/case-imports/data-driven/preview", headers=headers, json={
        "template": payload, "rows": [{"name": "相同输入", "variables": {
            "title_alias": title, "active": False, "optional": None, "metadata": actual["metadata"],
            "zero": 0, "expected_code": "200", "expected_type": "string",
        }}],
    })
    assert generated.status_code == 200, generated.text
    assert json.loads(generated.json()["data"]["cases"][0]["case"]["body"]) == actual


@pytest.mark.parametrize("headers_value", [None, "bad\r\nheader", "含中文"])
def test_invalid_headers_are_configuration_results_and_preflight_findings(client, context, monkeypatch, headers_value):
    headers, base = context

    def unexpected_request(*args, **kwargs):
        raise AssertionError("Invalid requests must be rejected before sending")

    monkeypatch.setattr("httpx.HTTPTransport.handle_request", unexpected_request)
    case = client.post(f"{base}/cases", headers=headers, json={
        "name": "错误请求头", "url": "https://example.invalid", "headers": {"X-Test": headers_value},
        "assertions": [{"type": "status_code", "value": 200}],
    }).json()["data"]
    checked = client.post(f"{base}/cases/preflight", headers=headers).json()["data"]
    assert any("请求头格式" in issue for issue in checked["steps"][0]["issues"])
    response = client.post(f"/api/v1/cases/{case['id']}/run", headers=headers)
    assert response.status_code == 200, response.text
    assert response.json()["data"]["status"] == "error"
    assert response.json()["data"]["error_kind"] == "configuration"


@pytest.mark.parametrize("variables", [{}, {"first": "{{second}}", "second": "{{first}}"}])
def test_missing_or_cyclic_assertion_variables_prevent_network_calls(client, context, monkeypatch, variables):
    headers, base = context
    for name, value in variables.items():
        client.post("/api/v1/env-vars", headers=headers, json={"name": name, "value": value})

    def unexpected_request(*args, **kwargs):
        raise AssertionError("Unresolved assertions must be rejected before sending")

    monkeypatch.setattr("httpx.HTTPTransport.handle_request", unexpected_request)
    case = client.post(f"{base}/cases", headers=headers, json={
        "name": "变量校验", "url": "https://example.invalid",
        "assertions": [{"type": "status_code", "value": "{{first}}"}],
    }).json()["data"]
    checked = client.post(f"{base}/cases/preflight", headers=headers).json()["data"]
    assert "first" in "".join(checked["steps"][0]["issues"])
    result = client.post(f"/api/v1/cases/{case['id']}/run", headers=headers).json()["data"]
    assert result["error_kind"] == "configuration" and "变量未解析" in result["error_message"]


def test_existing_unquoted_numeric_placeholders_still_run(client, context, target):
    headers, base = context
    client.post("/api/v1/env-vars", headers=headers, json={"name": "quantity", "value": "3"})
    response = client.post("/api/v1/cases/debug", headers=headers, json={
        "url": target + "/echo", "method": "POST", "body_type": "json", "body": '{"count":{{quantity}}}',
        "assertions": [{"type": "status_code", "value": 200}],
    })
    result = response.json()["data"]
    assert result["status"] == "success", result
    assert json.loads(result["response"]["json"]["body"]) == {"count": 3}


def test_explicit_content_type_and_literal_request_values_are_preserved(client, context, target):
    headers, _ = context
    response = client.post("/api/v1/cases/debug", headers=headers, json={
        "url": target + "/echo", "method": "POST", "body_type": "json", "body": '{"count":3}',
        "headers": {"content-type": "application/custom+json", "X-Literal": "{{literal}}"},
        "params": {"raw": "{{literal}}"}, "assertions": [{"type": "status_code", "value": 200}],
    })
    result = response.json()["data"]
    assert result["status"] == "success", result
    request_headers = result["request"]["headers"]
    assert [value for name, value in request_headers.items() if name.lower() == "content-type"] == ["application/custom+json"]
    assert request_headers["X-Literal"] == "{{literal}}"
    assert result["response"]["json"]["query"] == [["raw", "{{literal}}"]]

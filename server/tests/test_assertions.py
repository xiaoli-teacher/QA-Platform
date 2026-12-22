"""断言引擎单元测试（纯函数，无网络）。"""
import pytest

from app.services.assertions import JsonPathError, compare, get_json_value, run_assertions


def test_json_path():
    data = {"data": {"items": [{"id": 1}, {"id": 2}], "total": 2}}
    found, v = get_json_value(data, "$.data.total")
    assert found and v == 2
    found, v = get_json_value(data, "$.data.items[1].id")
    assert found and v == 2
    found, _ = get_json_value(data, "$.data.not_exist")
    assert not found


def test_json_path_supports_quoted_keys_and_rejects_unconsumed_tokens():
    data = {'元.数据': [{"ok": True}, {'q"uote': None, "": 0}]}
    assert get_json_value(data, '$["元.数据"][0].ok') == (True, True)
    assert get_json_value(data, '$["元.数据"][-1]["q\\"uote"]') == (True, None)
    assert get_json_value(data, '$["元.数据"][1][""]') == (True, 0)
    assert get_json_value(data, '$["missing"][0]') == (False, None)
    for invalid in ('$.', '$.absent!', '$..data', '$[*]', '$["unterminated]'):
        with pytest.raises(JsonPathError):
            get_json_value(data, invalid)


@pytest.mark.parametrize("op,expected,actual,passed", [
    ("eq", 200, 200, True),
    ("eq", 200, "200", True),       # 数值宽松相等
    ("eq", "ok", "ok ", False),     # 字符串严格
    ("ne", 1, 2, True),
    ("gt", 10, 20, True),
    ("ge", 10, 10, True),
    ("lt", 1000, 500, True),
    ("le", 1000, 2000, False),
    ("contains", "success", "操作 success 完成", True),
    ("not_contains", "error", "ok", True),
    ("startswith", "application/json", "application/json; charset=utf-8", True),
    ("endswith", ".json", "data.json", True),
    ("regex", r"\d{4}-\d{2}-\d{2}", "date: 2025-01-01", True),
    ("exists", None, "v", True),
    ("not_exists", None, None, True),
])
def test_compare(op, expected, actual, passed):
    got, _msg = compare(op, expected, actual)
    assert got is passed


def test_run_assertions_mixed():
    ctx = {
        "status_code": 200,
        "headers": {"content-type": "application/json"},
        "body_text": '{"code":0,"data":{"id":7}}',
        "json": {"code": 0, "data": {"id": 7}},
        "duration_ms": 80,
    }
    results = run_assertions([
        {"type": "status_code", "op": "eq", "value": 200},
        {"type": "json", "path": "$.data.id", "op": "eq", "value": 7, "desc": "id 正确"},
        {"type": "json", "path": "$.data.missing", "op": "not_exists"},
        {"type": "header", "path": "content-type", "op": "contains", "value": "json"},
        {"type": "body", "op": "contains", "value": '"code":0'},
        {"type": "duration", "op": "lt", "value": 1000},
    ], ctx)
    assert len(results) == 6
    assert all(r["passed"] for r in results), [r["message"] for r in results if not r["passed"]]


def test_run_assertions_failure_path():
    ctx = {"status_code": 500, "headers": {}, "body_text": "", "json": None, "duration_ms": 10}
    results = run_assertions([{"type": "status_code", "op": "eq", "value": 200}], ctx)
    assert results[0]["passed"] is False
    # JSON 断言遇到非 JSON 响应不应崩溃
    results = run_assertions([{"type": "json", "path": "$.a", "op": "eq", "value": 1}], ctx)
    assert results[0]["passed"] is False


@pytest.mark.parametrize("expected,actual", [
    ("9007199254740993", "9007199254740992"),
    ("9007199254740993", 9007199254740992),
    ("123456789012345678901234567890.01", "123456789012345678901234567890.02"),
    ({"flag": True}, {"flag": 1}),
    ({"id": "01"}, {"id": "1"}),
    ({"id": "1"}, {"id": 1}),
    ([1, 2], [2, 1]),
    (None, "None"), (False, "False"),
])
def test_equality_rejects_precision_loss_and_json_type_mismatches(expected, actual):
    assert compare("eq", expected, actual)[0] is False
    assert compare("ne", expected, actual)[0] is True


def test_structural_equality_and_exact_numeric_ordering():
    expected = {"a": [{"id": 9007199254740993, "enabled": False}], "b": None}
    actual = {"b": None, "a": [{"enabled": False, "id": 9007199254740993}]}
    assert compare("eq", expected, actual)[0]
    assert compare("eq", '{"b":null,"a":[{"enabled":false,"id":9007199254740993}]}', actual)[0]
    assert compare("gt", "9007199254740992", "9007199254740993")[0]
    assert not compare("lt", "9007199254740992", "9007199254740993")[0]
    assert not compare("gt", 1, "Infinity")[0]

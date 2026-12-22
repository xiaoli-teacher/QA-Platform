import pytest

from app.services.assertions import run_assertions


@pytest.mark.parametrize("response,passed", [
    ({"items": [{"id": 1}]}, True), ({"items": [{"id": "1"}]}, False),
    ({"items": [{}]}, False), ({"items": []}, True), ({}, False), (None, False),
])
def test_json_schema_checks_required_fields_and_array_item_types(response, passed):
    schema = {"type": "object", "required": ["items"], "properties": {"items": {"type": "array", "items": {
        "$ref": "#/$defs/item"}}}, "$defs": {"item": {
            "type": "object", "required": ["id"], "properties": {"id": {"type": "integer"}}}}}
    result, = run_assertions([{"type": "json_schema", "value": schema}], {"json": response, "json_parsed": True})
    assert result["passed"] is passed
    if not passed:
        assert "$" in result["message"]


@pytest.mark.parametrize("schema", ['{"type":', {"type": "wrong"}, {"$schema": []}, {"$ref": "https://example.invalid/schema"}])
def test_bad_or_unresolved_contract_is_a_failed_assertion(schema):
    result, = run_assertions([{"type": "json_schema", "value": schema}], {"json": {}, "json_parsed": True})
    assert result["passed"] is False and "契约" in result["message"]


def test_schema_null_and_non_json_response_are_distinguished():
    rule = {"type": "json_schema", "value": '{"type":"null"}'}
    assert run_assertions([rule], {"json": None, "json_parsed": True})[0]["passed"]
    assert not run_assertions([rule], {"json": None, "json_parsed": False})[0]["passed"]

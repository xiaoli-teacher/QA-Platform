"""Shared variable expansion for case generation, preflight and execution."""
from copy import deepcopy
import json
import re

import httpx

_VARIABLE = re.compile(r"\{\{([^{}]+)\}\}")
HEADER_NAME = re.compile(r"[!#$%&'*+\-.^_|`~0-9A-Za-z]+")


def validate_headers(headers):
    parsed = httpx.Headers(headers)
    for name, value in parsed.raw:
        invalid_value = any((byte < 32 and byte != 9) or byte == 127 for byte in value)
        if not HEADER_NAME.fullmatch(name.decode("ascii")) or invalid_value:
            raise ValueError("请求头包含非法名称或控制字符")
    return parsed


def find_variables(value) -> set[str]:
    if isinstance(value, str):
        return set(_VARIABLE.findall(value))
    if isinstance(value, dict):
        value = value.values()
    elif not isinstance(value, list):
        return set()
    return set().union(*(find_variables(item) for item in value))


def render(value, variables: dict, *, typed=False, recursive=False):
    """Expand values once, or follow environment aliases with cycle detection."""
    def resolve(match, active):
        name = match[1]
        if name not in variables or name in active:
            return match[0]
        item = variables[name]
        return walk(item, active | {name}) if recursive else deepcopy(item)

    def as_text(match, active):
        item = resolve(match, active)
        return item if isinstance(item, str) else json.dumps(item, ensure_ascii=False, allow_nan=False)

    def walk(item, active):
        if isinstance(item, str):
            match = _VARIABLE.fullmatch(item)
            if typed and match:
                return resolve(match, active)
            return _VARIABLE.sub(lambda match: as_text(match, active), item)
        if isinstance(item, dict):
            return {key: walk(child, active) for key, child in item.items()}
        if isinstance(item, list):
            return [walk(child, active) for child in item]
        return item

    return walk(value, set())


def render_case(case: dict, variables: dict, *, recursive=False, allow_unquoted=False) -> dict:
    result = render({key: value for key, value in case.items() if key not in ("body", "assertions")},
                    variables, recursive=recursive)
    body = case.get("body") or ""
    if (case.get("body_type") or "none").lower() == "json" and body.strip():
        try:
            parsed = json.loads(body)
        except json.JSONDecodeError:
            if not allow_unquoted:
                raise
            # Older saved cases can place numeric placeholders outside JSON strings.
            try:
                parsed = json.loads(render(body, variables, recursive=recursive))
            except json.JSONDecodeError as exc:
                raise ValueError(f"JSON Body 格式错误：{exc}") from exc
        else:
            parsed = render(parsed, variables, typed=True, recursive=recursive)
        result["body"] = json.dumps(parsed, ensure_ascii=False, allow_nan=False, indent=2)
    else:
        result["body"] = render(body, variables, recursive=recursive)
    result["assertions"] = []
    for rule in case.get("assertions") or []:
        rendered = render({key: value for key, value in rule.items() if key != "value"},
                          variables, recursive=recursive)
        rendered["value"] = render(rule.get("value"), variables, typed=True, recursive=recursive)
        result["assertions"].append(rendered)
    return result

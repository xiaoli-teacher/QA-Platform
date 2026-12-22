"""只读检查已保存用例的变量依赖和请求配置。"""
from urllib.parse import urlsplit

import httpx
from sqlalchemy.orm import Session

from ..core.exceptions import BizError
from ..models.project import Project
from . import assertions
from .batch_execution import ordered_cases
from .environments import describe_target, get_environment, load_variables
from .executor import _full_url, build_variables
from .case_templates import find_variables, render, render_case, validate_headers


def _extraction_names(case: dict) -> set[str]:
    return {
        rule.get("name", "").strip() for rule in case["assertions"]
        if (rule.get("type") or "").lower() == "extract" and rule.get("name", "").strip()
    }


def _request_issues(case: dict, target: dict, values: dict) -> list[str]:
    issues = []
    try:
        prepared = render_case(case, values, recursive=True, allow_unquoted=True)
    except (ValueError, TypeError, RecursionError):
        prepared = render(case, values, recursive=True)
        if not find_variables(prepared.get("body")):
            issues.append("请求体不是有效的 JSON。")
    path = prepared["url"].strip()
    if not find_variables(path):
        try:
            parts = urlsplit(path)
            if parts.scheme and parts.scheme not in ("http", "https"):
                issues.append("请求路径使用了不支持的协议，请使用 HTTP(S) 地址或相对路径。")
            if target["id"] is not None and (parts.scheme or parts.netloc or "\\" in path):
                issues.append("当前命名环境要求使用相对请求路径。")
            url = httpx.URL(_full_url(path, target["base_url"]))
            if url.scheme not in ("http", "https") or not url.host:
                issues.append("请求目标需要有效的 HTTP(S) 地址，请核对路径和 Base URL。")
        except (ValueError, httpx.InvalidURL):
            issues.append("请求目标地址无效，请核对路径和 Base URL。")
    try:
        validate_headers(prepared.get("headers") or {})
    except (ValueError, TypeError):
        issues.append("请求头格式无效，请使用文本值并检查非法字符。")
    for rule in prepared["assertions"]:
        kind = (rule.get("type") or "").lower()
        source = (rule.get("source") or "json").lower()
        if kind == "json_schema" and not find_variables(rule.get("value")):
            from jsonschema.exceptions import SchemaError
            from .json_contract import contract_validator

            try:
                contract_validator(rule.get("value"))
            except (ValueError, SchemaError, RecursionError):
                issues.append("有 JSON 结构契约不是有效的 Schema，请核对类型、必填字段和属性定义。")
        if (kind == "json" or (kind == "extract" and source == "json")) and not find_variables(rule.get("path")):
            try:
                assertions.get_json_value({}, rule.get("path") or "$")
            except assertions.JsonPathError:
                issues.append("有 JSON 断言或提取规则的路径格式无效。")
        if kind == "extract" and (not rule.get("name", "").strip() or source not in ("json", "header", "body")):
            issues.append("有变量提取规则缺少名称或来源无效。")
    if not case["assertions"]:
        issues.append("用例还没有断言，请补充预期结果。")
    return list(dict.fromkeys(issues))


def check_execution(db: Session, project_id: int, environment_id: int | None,
                    case_ids: list[int] | None = None) -> dict:
    project = db.get(Project, project_id)
    if project is None:
        raise BizError("项目不存在", code=404, http_status=404)
    env = get_environment(db, project_id, environment_id) if environment_id is not None else None
    target = describe_target(project, env)
    cases = [case.to_dict() for case in ordered_cases(db, project_id, case_ids)]
    values = build_variables(load_variables(db, project_id, env))
    producers = {}
    for position, case in enumerate(cases, start=1):
        for name in _extraction_names(case):
            producers.setdefault(name, position)
    available = {}
    steps = []
    for position, case in enumerate(cases, start=1):
        fields = {
            "URL": case["url"], "Headers": case["headers"], "Params": case["params"],
            "Body": case["body"] if case["body_type"] != "none" else "",
            "断言": case["assertions"],
        }
        dependencies = []
        issues = []
        for field, value in fields.items():
            for name in sorted(find_variables(render(value, values, recursive=True))):
                if name in available:
                    dependencies.append({"variable": name, "position": available[name]})
                elif name in producers:
                    issues.append(f"{field} 中的变量 {name} 要到第 {producers[name]} 步才会提取，请调整前置用例。")
                else:
                    issues.append(f"{field} 中缺少变量 {name}，请配置变量或加入提取它的前置用例。")
        issues.extend(_request_issues(case, target, values))
        steps.append({
            "id": case["id"], "name": case["name"], "method": case["method"], "url": case["url"],
            "position": position, "issues": issues,
            "dependencies": list({(item["variable"], item["position"]): item for item in dependencies}.values()),
        })
        for name in _extraction_names(case):
            available[name] = position
            values[name] = "{{" + name + "}}"
    return {
        "environment": target, "steps": steps,
        "issue_count": sum(len(step["issues"]) for step in steps),
        "dependency_count": sum(len(step["dependencies"]) for step in steps),
    }

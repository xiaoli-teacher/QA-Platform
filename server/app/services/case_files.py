"""Editable case files; parsing never sends requests or invokes an AI service."""
import csv
from hashlib import sha256
from io import StringIO
import json
import re

from pydantic import ValidationError

from ..core.exceptions import BizError
from ..schemas.case import CaseIn


def revision(case):
    return sha256(json.dumps(CaseIn.model_validate(case.to_dict()).model_dump(),
                            sort_keys=True, ensure_ascii=False).encode()).hexdigest()


def status_assertions(expected):
    text = str(expected or "")
    codes = set(re.findall(r"(?<!\d)([1-5]\d{2})(?!\d|秒|字符)", text))
    if len(codes) == 1 and re.search(r"返回|状态|HTTP|响应码", text, re.I):
        return [{"type": "status_code", "op": "eq", "value": int(codes.pop())}]
    return []


def point_case(point):
    api = point.get("api") or {}
    body = api.get("body")
    assertions = api.get("assertions") or []
    if not assertions and type(api.get("expected_status")) is int and 100 <= api["expected_status"] <= 599:
        assertions = [{"type": "status_code", "op": "eq", "value": api["expected_status"]}]
    if not assertions:
        assertions = status_assertions(point.get("expected"))
    data = {key: api[key] for key in ("method", "url", "headers", "params", "timeout_s") if key in api}
    data.update(name=f"[{point.get('module', '导入')}] {point.get('title', '未命名')}"[:128],
                body_type=api.get("body_type") or ("json" if body is not None else "none"),
                body=body if isinstance(body, str) else json.dumps(body, ensure_ascii=False) if body is not None else "",
                assertions=assertions, enabled=False)
    warnings = []
    if not assertions:
        warnings.append("未提供唯一明确的 HTTP 预期或结构化断言，请补充断言")
    description = str(point.get("precondition", "")) + " ".join(map(str, point.get("steps") or []))
    if re.search(r"Cookie|CSRF", description, re.I) and not data.get("headers"):
        warnings.append("前置要求 Cookie/CSRF，但未提供可执行请求头，请补充登录步骤及请求头")
    if len(re.findall(r"\b(?:GET|POST|PUT|PATCH|DELETE)\s+[/h]", description)) > 1:
        warnings.append("包含多次请求，请拆成有序用例；当前草稿只执行接口字段中的一次请求")
    return CaseIn.model_validate(data), warnings


def parse_cases(document, kind):
    if len(document.encode("utf-8")) > 1024 * 1024:
        raise BizError("用例文件不能超过 1 MiB")
    notes = []
    try:
        if kind == "markdown":
            blocks = re.findall(r"```json\s*\n(.*?)```", document, re.S | re.I)
            if blocks:
                if len(blocks) != 1:
                    raise ValueError("Markdown 请只保留一个 JSON 用例代码块")
                rows = json.loads(blocks[0])
            else:
                rows = []
                notes.append("文字测试点仅提取接口与明确状态码；请求体、认证、等待与多步操作须人工补全")
                for block in re.split(r"(?m)^-\s+\[[ xX]\]\s+\*\*", document)[1:]:
                    title = block.split("**", 1)[0]
                    api = re.search(r"接口[：:]\s*`?(GET|POST|PUT|PATCH|DELETE|HEAD|OPTIONS)\s+([^\s`]+)", block)
                    expected = re.search(r"预期[：:]\s*(.*)", block)
                    if api:
                        rows.append({"name": title, "method": api[1], "url": api[2],
                                     "assertions": status_assertions(expected[1] if expected else "")})
        elif kind == "csv":
            reader = csv.DictReader(StringIO(document.lstrip("\ufeff")))
            if not reader.fieldnames or len(set(reader.fieldnames)) != len(reader.fieldnames):
                raise ValueError("CSV 表头为空或重复，请使用导入模板")
            rows = list(reader)
        else:
            rows = json.loads(document.lstrip("\ufeff"))
        if isinstance(rows, dict):
            if rows.get("format", "qa-platform-cases/v1") != "qa-platform-cases/v1":
                raise ValueError("不支持此用例文件版本")
            rows = rows.get("cases")
        if not isinstance(rows, list) or not 1 <= len(rows) <= 500:
            raise ValueError("文件需要包含 1–500 条用例；自然语言测试说明需先补齐可执行请求")
        json.dumps(rows, allow_nan=False)
        result = []
        for index, original in enumerate(rows, 1):
            if not isinstance(original, dict):
                raise ValueError(f"第 {index} 条不是用例对象")
            row = {k: v for k, v in original.items() if v != ""} if kind == "csv" else dict(original)
            if set(row) - (set(CaseIn.model_fields) | {"id", "revision"}):
                raise ValueError(f"第 {index} 条含不支持的字段，请按模板填写（例如 headers、assertions）")
            identifier, version = row.pop("id", None), row.pop("revision", None)
            if kind == "csv":
                for field in ("headers", "params", "assertions"):
                    if field in row:
                        row[field] = json.loads(row[field])
            row["method"] = str(row.get("method", "GET")).upper()
            if isinstance(row.get("body"), (dict, list)):
                row["body"] = json.dumps(row["body"], ensure_ascii=False)
                row.setdefault("body_type", "json")
            row["enabled"] = False
            case = CaseIn.model_validate(row)
            if identifier is not None and (isinstance(identifier, bool) or not str(identifier).isdigit()):
                raise ValueError(f"第 {index} 条的 ID 必须是正整数")
            identifier = int(identifier) if identifier is not None else None
            if identifier is not None and identifier < 1:
                raise ValueError(f"第 {index} 条的 ID 必须是正整数")
            result.append({"id": identifier, "revision": version, "case": case.model_dump(),
                           "warnings": [] if case.assertions else ["缺少断言，核对后再启用"]})
        return result, notes
    except (ValueError, TypeError, ValidationError, RecursionError, csv.Error) as exc:
        # Do not echo document fragments that can contain credentials.
        message = str(exc) if type(exc) is ValueError else "字段类型或 JSON/CSV 格式不符合要求"
        if isinstance(exc, json.JSONDecodeError):
            message = "JSON 格式错误；CSV 的 headers、params、assertions 列也必须是 JSON"
        raise BizError(message, code=422, http_status=422) from exc

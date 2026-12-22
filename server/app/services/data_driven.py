"""Expand a request template into ordinary case drafts for review and regression."""
from hashlib import sha256
import json

from pydantic import ValidationError

from ..core.exceptions import BizError
from ..schemas.case import CaseIn, DataDrivenIn
from .case_templates import find_variables, render_case

MAX_DATA_BYTES = 1024 * 1024


def case_fingerprint(case: CaseIn) -> str:
    content = case.model_dump(exclude={"enabled", "sort"})
    return sha256(json.dumps(content, ensure_ascii=False, sort_keys=True, allow_nan=False).encode("utf-8")).hexdigest()


def remaining_variables(case: CaseIn) -> list[str]:
    return sorted(find_variables(case.model_dump()))


def build_data_cases(payload: DataDrivenIn) -> list[CaseIn]:
    try:
        encoded = json.dumps(payload.model_dump(), ensure_ascii=False, allow_nan=False).encode("utf-8")
    except (ValueError, RecursionError) as exc:
        raise BizError("数据包含无效数值或嵌套过深，请使用标准 JSON") from exc
    if len(encoded) > MAX_DATA_BYTES:
        raise BizError("模板与测试数据合计不能超过 1 MiB")

    template = payload.template.model_dump(exclude={"name", "enabled", "sort"})
    try:
        template = render_case(template, {})
    except (ValueError, TypeError, RecursionError) as exc:
        raise BizError('模板 Body 不是合法 JSON，请给占位符加双引号，例如 {"limit":"{{limit}}"}') from exc
    references = find_variables(template)
    data_keys = set().union(*(row.variables for row in payload.rows))
    required = references & data_keys
    if not required:
        raise BizError("请求或断言中没有匹配到数据变量，请先在模板填写 {{变量名}}")
    names = [row.name for row in payload.rows]
    if len(set(names)) != len(names):
        raise BizError("数据行的场景名称重复，请为每组数据填写不同名称")

    drafts = []
    for index, row in enumerate(payload.rows, start=1):
        missing = required - row.variables.keys()
        if missing:
            raise BizError(f"第 {index} 行缺少数据变量 {'、'.join(sorted(missing))}")
        data = render_case(template, row.variables)
        data["name"] = f"{payload.template.name.strip()} · {row.name}"
        data["enabled"] = False
        data["sort"] = 0
        try:
            drafts.append(CaseIn.model_validate(data))
        except ValidationError as exc:
            field = ".".join(str(part) for part in exc.errors()[0]["loc"])
            raise BizError(f"第 {index} 行生成的 {field} 不符合用例要求，请调整模板或数据") from exc
    return drafts

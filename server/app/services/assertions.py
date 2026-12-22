"""断言引擎（纯函数，无 IO，可独立单元测试）。

断言格式（存于 api_cases.assertions JSON 列）：
    {"type": "status_code", "op": "eq", "value": 200, "desc": "状态码 200"}
    {"type": "json",  "path": "$.data.id", "op": "eq", "value": 1, "desc": "返回 id"}
    {"type": "header", "path": "content-type", "op": "contains", "value": "json"}
    {"type": "body",  "op": "contains", "value": "success"}
    {"type": "duration", "op": "lt", "value": 1000}   # 毫秒

比较符 13 种：eq ne gt ge lt le contains not_contains startswith endswith regex exists not_exists
"""
import json
import re
from decimal import Decimal, InvalidOperation


class JsonPathError(Exception):
    pass


_PATH_STEP = re.compile(r'\.([A-Za-z0-9_\-]+)|\[(-?[0-9]+)\]|\[("(?:[^"\\\x00-\x1f]|\\.)*")\]')


def _path_tokens(path: str) -> list[str | int]:
    if not isinstance(path, str) or not path.startswith("$"):
        raise JsonPathError("路径必须以 $ 开头，如 $.data.id")
    tokens = []
    offset = 1
    while offset < len(path):
        match = _PATH_STEP.match(path, offset)
        if match is None:
            raise JsonPathError('JSON 路径格式错误，请使用 $.data.id 或 $["字段名"]')
        key, index, quoted_key = match.groups()
        try:
            if key is not None:
                tokens.append(key)
            elif index is not None:
                tokens.append(int(index))
            else:
                tokens.append(json.loads(quoted_key))
        except ValueError as exc:
            raise JsonPathError("JSON 路径中的索引或字段名无效") from exc
        offset = match.end()
    return tokens


def get_json_value(data, path: str):
    """读取点号字段、引号字段或数组索引，返回 (found, value)。"""
    cur = data
    for key in _path_tokens(path):
        if isinstance(key, str) and isinstance(cur, dict) and key in cur:
            cur = cur[key]
        elif isinstance(key, int) and isinstance(cur, list) and -len(cur) <= key < len(cur):
            cur = cur[key]
        else:
            return False, None
    return True, cur


def _has_json(ctx: dict) -> bool:
    return ctx.get("json_parsed", ctx.get("json") is not None)


def _to_number(v):
    if isinstance(v, bool) or v is None:
        return None
    try:
        number = Decimal(str(v).strip())
        return number if number.is_finite() else None
    except (InvalidOperation, ValueError, TypeError):
        return None


def _equal_values(expected, actual, *, coerce_strings=True):
    if expected is None or actual is None or isinstance(expected, bool) or isinstance(actual, bool):
        return type(expected) is type(actual) and expected == actual
    if isinstance(expected, dict) or isinstance(actual, dict):
        return (isinstance(expected, dict) and isinstance(actual, dict) and expected.keys() == actual.keys()
                and all(_equal_values(expected[key], actual[key], coerce_strings=False) for key in expected))
    if isinstance(expected, list) or isinstance(actual, list):
        return (isinstance(expected, list) and isinstance(actual, list) and len(expected) == len(actual)
                and all(_equal_values(left, right, coerce_strings=False) for left, right in zip(expected, actual)))
    if not coerce_strings and (isinstance(expected, str) or isinstance(actual, str)):
        return type(expected) is type(actual) and expected == actual
    left, right = _to_number(expected), _to_number(actual)
    if left is not None and right is not None:
        return left == right
    return type(expected) is type(actual) and expected == actual


def compare(op: str, expected, actual) -> tuple[bool, str]:
    """返回 (是否通过, 人类可读说明)。expected/actual 都是原始值。"""
    op = (op or "eq").lower()

    if op == "exists":
        return (actual is not None), f"字段{'存在' if actual is not None else '不存在'}"
    if op == "not_exists":
        return (actual is None), f"字段{'不应存在但存在' if actual is not None else '不存在'}"

    if op in ("gt", "ge", "lt", "le"):
        e, a = _to_number(expected), _to_number(actual)
        if e is None or a is None:
            return False, f"数值比较失败：期望 {expected!r} / 实际 {actual!r} 无法转为数字"
        ok = {"gt": a > e, "ge": a >= e, "lt": a < e, "le": a <= e}[op]
        sym = {"gt": ">", "ge": ">=", "lt": "<", "le": "<="}[op]
        return ok, f"实际 {a} {sym} {e}"

    if op in ("eq", "ne"):
        if isinstance(actual, (dict, list)) and isinstance(expected, str):
            try:
                expected = json.loads(expected)
            except (ValueError, RecursionError):
                pass
        equal = _equal_values(expected, actual)
        return (equal if op == "eq" else not equal), f"期望{'不等于' if op == 'ne' else ''} {expected!r}，实际 {actual!r}"
    es, as_ = str(expected), str(actual)
    if op == "contains":
        return as_.find(es) >= 0, f"实际值应包含 {expected!r}，实际 {actual!r}"
    if op == "not_contains":
        return as_.find(es) < 0, f"实际值不应包含 {expected!r}，实际 {actual!r}"
    if op == "startswith":
        return as_.startswith(es), f"实际值应以 {expected!r} 开头，实际 {actual!r}"
    if op == "endswith":
        return as_.endswith(es), f"实际值应以 {expected!r} 结尾，实际 {actual!r}"
    if op == "regex":
        try:
            return re.search(es, as_) is not None, f"正则 {expected!r} 匹配实际 {actual!r}"
        except re.error as e:
            return False, f"正则表达式非法: {e}"

    return False, f"不支持的比较符: {op}"


def _extract_one(a: dict, ctx: dict) -> tuple[bool, object]:
    """提取单条变量。source: json(默认)/header/body，路径用 path 指定。"""
    source = (a.get("source") or "json").lower()
    try:
        if source == "json":
            if not _has_json(ctx):
                return False, None
            return get_json_value(ctx["json"], a.get("path") or "$")
        if source == "header":
            headers = {k.lower(): v for k, v in (ctx.get("headers") or {}).items()}
            value = headers.get((a.get("path") or "").lower())
            return value is not None, value
        if source == "body":
            return True, ctx.get("body_text") or ""
    except JsonPathError:
        return False, None
    return False, None


def extract_variables(assertions: list[dict], ctx: dict) -> dict:
    """从响应中按断言配置提取变量，返回 {变量名: 原始值}。

    与断言共用一行配置（type=extract），但提取失败只显示 FAIL，不中断执行。
    """
    out = {}
    for a in assertions or []:
        if (a.get("type") or "").lower() != "extract":
            continue
        name = (a.get("name") or "").strip()
        if not name:
            continue
        found, value = _extract_one(a, ctx)
        if found:
            out[name] = value
    return out


def run_assertions(assertions: list[dict], ctx: dict) -> list[dict]:
    """执行一组断言。

    ctx: {"status_code": int|None, "headers": dict, "body_text": str,
          "json": Any|None, "duration_ms": int}
    返回每条断言的结果：{"desc","type","path","op","expected","actual","passed","message"}
    """
    results = []
    for a in assertions or []:
        a_type = (a.get("type") or "status_code").lower()
        op = a.get("op") or "eq"
        expected = a.get("value")
        desc = a.get("desc") or f"{a_type} {op} {expected!r}"
        actual = None
        passed, message = False, ""

        try:
            if a_type == "status_code":
                actual = ctx.get("status_code")
            elif a_type == "json":
                if not _has_json(ctx):
                    raise JsonPathError("响应不是合法 JSON，无法断言 JSON 字段")
                found, actual = get_json_value(ctx["json"], a.get("path") or "$")
                if not found and op not in ("not_exists", "exists"):
                    # 路径不存在直接判失败；exists/not_exists 交给 compare 处理
                    passed, message = False, f"路径 {a.get('path')} 在响应中不存在"
                    results.append(_pack(a, desc, a_type, op, expected, actual, passed, message))
                    continue
            elif a_type == "json_schema":
                from .json_contract import check_contract

                if not _has_json(ctx):
                    raise JsonPathError("响应不是合法 JSON，无法校验结构契约")
                passed, message = check_contract(expected, ctx["json"])
                results.append(_pack(a, a.get("desc") or "JSON 结构契约", a_type, op,
                                     expected, "响应 JSON", passed, message))
                continue
            elif a_type == "header":
                headers = {k.lower(): v for k, v in (ctx.get("headers") or {}).items()}
                actual = headers.get((a.get("path") or "").lower())
            elif a_type == "body":
                actual = ctx.get("body_text") or ""
                # 长文本截断展示
                show = actual if len(actual) <= 200 else actual[:200] + "...(截断)"
                passed, message = compare(op, expected, actual)
                results.append(_pack(a, desc, a_type, op, expected, show, passed, message))
                continue
            elif a_type == "duration":
                actual = ctx.get("duration_ms") or 0
            elif a_type == "extract":
                # 提取变量：找到值即通过，找不到显示 FAIL
                found, actual = _extract_one(a, ctx)
                passed = found
                message = f"已提取变量 {a.get('name')} = {str(actual)[:100]}" if found else \
                    f"提取失败：{a.get('source') or 'json'} 路径 {a.get('path')} 不存在"
                results.append(_pack(a, desc or f"提取变量 {a.get('name')}", a_type, op,
                                     expected, actual, passed, message))
                continue
            else:
                message = f"未知断言类型: {a_type}"
                results.append(_pack(a, desc, a_type, op, expected, actual, False, message))
                continue

            passed, message = compare(op, expected, actual)
        except JsonPathError as e:
            message = str(e)
        except Exception as e:  # 断言自身出错不能中断整批
            message = f"断言执行异常: {e}"

        results.append(_pack(a, desc, a_type, op, expected, actual, passed, message))

    return results


def _pack(a, desc, a_type, op, expected, actual, passed, message) -> dict:
    return {
        "desc": desc,
        "type": a_type,
        "path": a.get("path") or "",
        "op": op,
        "expected": expected if a_type != "body" else str(expected)[:200],
        "actual": actual if not isinstance(actual, (dict, list)) else json.dumps(actual, ensure_ascii=False)[:500],
        "passed": bool(passed),
        "message": message,
    }

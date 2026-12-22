"""Validate response JSON using a self-contained JSON Schema."""
import json

from jsonschema import exceptions, validators
from referencing import Registry
from referencing.exceptions import Unresolvable


def contract_validator(value):
    schema = json.loads(value) if isinstance(value, str) else value
    if not isinstance(schema, (dict, bool)):
        raise ValueError("JSON 结构契约应为 JSON Schema 对象或布尔值")
    if isinstance(schema, dict) and "$schema" in schema:
        version = schema["$schema"]
        if not isinstance(version, str) or version not in validators.SPECIFICATIONS:
            raise ValueError("不支持此 JSON Schema 版本，请使用 Draft 7 或 2020-12 等标准版本")
    validator_class = validators.validator_for(schema)
    validator_class.check_schema(schema)
    return validator_class(schema, registry=Registry())


def check_contract(value, response):
    try:
        validator = contract_validator(value)
        error = next(validator.iter_errors(response), None)
        if error is None:
            return True, "响应符合 JSON 结构契约"
        path = "$" + "".join(f"[{json.dumps(part, ensure_ascii=False)}]" for part in error.absolute_path)
        return False, f"{path} 不符合契约（{error.validator}）：{error.message[:400]}"
    except (ValueError, exceptions.SchemaError, Unresolvable, RecursionError) as exc:
        return False, f"JSON 结构契约无法校验（{type(exc).__name__}），请检查 Schema 和本地引用"

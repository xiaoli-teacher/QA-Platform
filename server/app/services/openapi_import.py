"""Convert a bounded OpenAPI JSON document into reviewable HTTP case drafts."""
import json
import math
import re
from dataclasses import dataclass
from urllib.parse import unquote

from ..core.exceptions import BizError
from ..schemas.case import AssertionIn, CaseIn
from .case_templates import HEADER_NAME

MAX_DOCUMENT_BYTES = 1024 * 1024
MAX_OPERATIONS = 300
HTTP_METHODS = {"get", "head", "post", "put", "patch", "delete", "options"}
VARIABLE_NAME = r"[A-Za-z_][A-Za-z0-9_.-]{0,63}"
PATH_PARAMETER = re.compile(r"\{(" + VARIABLE_NAME + r")\}")
CASE_PARAMETER = re.compile(r"\{\{" + VARIABLE_NAME + r"\}\}")
SENSITIVE_HEADERS = {"authorization", "proxy-authorization", "cookie", "set-cookie", "x-api-key", "host"}
MISSING = object()


@dataclass
class OpenApiDraft:
    case: CaseIn
    document_path: str
    expected: str
    variables: list[str]
    notes: list[str]

    @property
    def key(self):
        return operation_key(self.case.method, self.case.url)

    def preview(self, exists: bool):
        return {
            "key": self.key, "method": self.case.method, "name": self.case.name,
            "path": self.document_path, "url": self.case.url, "expected": self.expected,
            "variables": self.variables, "notes": self.notes, "exists": exists,
        }


def operation_key(method: str, url: str) -> str:
    return f"{method.upper()} {CASE_PARAMETER.sub('{}', url.strip())}"


def _object(value):
    return value if isinstance(value, dict) else {}


def _resolve_object(root: dict, value) -> dict:
    """Resolve only in-document JSON pointers. Cycles and invalid pointers yield an empty object."""
    seen = set()
    for _ in range(16):
        if not isinstance(value, dict):
            return {}
        if "$ref" not in value:
            return value
        ref = value["$ref"]
        if not isinstance(ref, str) or not ref.startswith("#/") or ref in seen:
            return {}
        seen.add(ref)
        value = root
        for token in unquote(ref[2:]).split("/"):
            token = token.replace("~1", "/").replace("~0", "~")
            if not isinstance(value, dict) or token not in value:
                return {}
            value = value[token]
    return {}


def _example(root: dict, obj: dict, *, use_default: bool = False):
    if "example" in obj:
        return obj["example"]
    for value in _object(obj.get("examples")).values():
        item = _resolve_object(root, value)
        if "value" in item:
            return item["value"]
    schema = _resolve_object(root, obj.get("schema"))
    if "example" in schema:
        return schema["example"]
    schema_examples = schema.get("examples")
    if isinstance(schema_examples, list) and schema_examples:
        return schema_examples[0]
    return schema.get("default", MISSING) if use_default else MISSING


def _scalar_text(value) -> str | None:
    if isinstance(value, bool):
        return str(value).lower()
    if isinstance(value, int) or (isinstance(value, float) and math.isfinite(value)):
        return str(value)
    if isinstance(value, str) and len(value) <= 4000:
        return value
    return None


def _security_parameters(root: dict) -> set[tuple[str, str]]:
    schemes = _object(_object(root.get("components")).get("securitySchemes"))
    parameters = set()
    for value in schemes.values():
        scheme = _resolve_object(root, value)
        location, name = scheme.get("in"), scheme.get("name")
        if scheme.get("type") == "apiKey" and location in ("header", "query") and isinstance(name, str):
            parameters.add((location, name.lower() if location == "header" else name))
    return parameters


def _request_parameters(root, path_item, operation, variables, notes, security_parameters):
    parameters = {}
    for owner in (path_item, operation):
        rows = owner.get("parameters", [])
        if not isinstance(rows, list):
            continue
        for value in rows:
            param = _resolve_object(root, value)
            if not param and isinstance(value, dict) and "$ref" in value:
                notes.add("有参数引用无法在当前文档内解析")
            location, name = param.get("in"), param.get("name")
            if location in ("query", "header", "cookie", "path") and isinstance(name, str) and name:
                identity = name.lower() if location == "header" else name
                parameters[location, identity] = param

    headers, params = {}, {}
    for (location, identity), param in parameters.items():
        name = param["name"]
        if location == "path":
            continue
        if (location == "cookie" or (location, identity) in security_parameters
                or (location == "header" and identity in SENSITIVE_HEADERS)):
            notes.add("请在用例中配置鉴权参数或敏感请求头")
            continue
        if location == "header" and not HEADER_NAME.fullmatch(name):
            notes.add("有请求头名称需要人工检查")
            continue

        value = _scalar_text(_example(root, param, use_default=True))
        if location == "header" and value is not None and any(ord(char) < 32 or ord(char) > 126 for char in value):
            value = None
        if value is None and param.get("required") is True:
            schema = _resolve_object(root, param.get("schema"))
            value_type = schema.get("type")
            if re.fullmatch(VARIABLE_NAME, name) and value_type in (None, "string", "integer", "number", "boolean"):
                variables.add(name)
                value = "{{" + name + "}}"
            else:
                notes.add("有必填参数需要手工配置")
        if value is not None:
            (headers if location == "header" else params)[name] = value
    return headers, params


def _request_body(root, operation, notes):
    if "requestBody" not in operation:
        return "none", ""
    body = _resolve_object(root, operation["requestBody"])
    media = _object(_object(body.get("content")).get("application/json"))
    example = _example(root, media)
    if example is not MISSING:
        try:
            encoded = json.dumps(example, ensure_ascii=False, indent=2, allow_nan=False)
            if len(encoded.encode("utf-8")) <= 16000:
                return "json", encoded
        except (ValueError, RecursionError):
            pass
        notes.add("JSON 请求体示例过大或无效，请人工填写")
    elif media:
        if body.get("required") is True:
            notes.add("必填 JSON 请求体缺少示例，请人工填写")
    else:
        notes.add("请求体格式或引用需要人工检查")
    return "none", ""


def _success_assertion(operation, notes):
    codes = _object(operation.get("responses"))
    if "2XX" in codes:
        return [AssertionIn(op="regex", value=r"^2[0-9]{2}$", desc="OpenAPI 成功状态码")], "2XX"
    statuses = sorted(code for code in codes if re.fullmatch(r"2[0-9]{2}", code))
    if not statuses:
        notes.add("未声明成功状态码，请补充断言")
        return [], ""
    if len(statuses) == 1:
        return [AssertionIn(value=int(statuses[0]), desc="OpenAPI 成功状态码")], statuses[0]
    pattern = "^(?:" + "|".join(statuses) + ")$"
    return [AssertionIn(op="regex", value=pattern, desc="OpenAPI 成功状态码")], " / ".join(statuses)


def _path_to_url(path: str) -> str | None:
    if not path.startswith("/") or path.startswith("//") or any(c in path for c in "?#\\"):
        return None
    if any(c.isspace() or ord(c) < 32 for c in path):
        return None
    remainder = PATH_PARAMETER.sub("", path)
    if "{" in remainder or "}" in remainder:
        return None
    url = PATH_PARAMETER.sub(lambda match: "{{" + match[1] + "}}", path)
    return url if len(url) <= 500 else None


def _read_document(document: str):
    try:
        if len(document.encode("utf-8")) > MAX_DOCUMENT_BYTES:
            raise BizError("OpenAPI JSON 文件不能超过 1 MiB", code=400, http_status=400)
        root = json.loads(document.lstrip("\ufeff"))
        json.dumps(root, ensure_ascii=False, allow_nan=False).encode("utf-8")
    except (ValueError, RecursionError) as exc:
        raise BizError("无法解析 OpenAPI JSON，请检查文件格式与嵌套层级", code=422, http_status=422) from exc
    version = _object(root).get("openapi")
    if not isinstance(version, str) or not re.fullmatch(r"3\.[012]\.\d+", version):
        raise BizError("请选择 OpenAPI 3.x JSON 文档", code=422, http_status=422)
    if not isinstance(root.get("paths"), dict):
        raise BizError("OpenAPI 文档缺少 paths 对象", code=422, http_status=422)
    return root


def parse_openapi(document: str) -> tuple[list[OpenApiDraft], list[str]]:
    root = _read_document(document)
    security_parameters = _security_parameters(root)
    drafts = {}
    skipped_paths = 0
    skipped_methods = 0
    duplicates = 0
    seen = 0
    for path, item in root["paths"].items():
        if not path.startswith("/"):
            continue
        url = _path_to_url(path)
        path_item = _resolve_object(root, item)
        if not url or not path_item:
            skipped_paths += 1
            continue
        for method, operation in path_item.items():
            if method == "trace":
                skipped_methods += 1
            if method not in HTTP_METHODS or not isinstance(operation, dict):
                continue
            seen += 1
            if seen > MAX_OPERATIONS:
                raise BizError(f"单次最多预览 {MAX_OPERATIONS} 个接口，请拆分 OpenAPI 文档", code=422, http_status=422)
            method_name = method.upper()
            key = operation_key(method_name, url)
            if key in drafts:
                duplicates += 1
                continue
            title = operation.get("summary") or operation.get("operationId")
            name = " ".join(title.split()) if isinstance(title, str) else ""
            variables = set(PATH_PARAMETER.findall(path))
            notes: set[str] = set()
            headers, params = _request_parameters(root, path_item, operation, variables, notes, security_parameters)
            body_type, body = _request_body(root, operation, notes)
            assertions, expected = _success_assertion(operation, notes)
            case = CaseIn(name=(name or f"{method_name} {path}")[:128], url=url, method=method_name,
                          headers=headers, params=params, body_type=body_type, body=body,
                          assertions=assertions, enabled=False)
            drafts[key] = OpenApiDraft(case, path, expected, sorted(variables), sorted(notes))
    if not drafts:
        raise BizError("文档没有可导入的 HTTP 接口，请检查 paths 和引用", code=422, http_status=422)
    notices = []
    if skipped_paths:
        notices.append(f"跳过 {skipped_paths} 个无法解析或格式不受支持的路径")
    if skipped_methods:
        notices.append(f"跳过 {skipped_methods} 个平台暂不支持的 TRACE 接口")
    if duplicates:
        notices.append(f"跳过 {duplicates} 个方法和路径结构重复的接口")
    return list(drafts.values()), notices

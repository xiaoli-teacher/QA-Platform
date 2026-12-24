"""同步 HTTP 用例执行引擎，供单条调试和 Celery 回归批次共用。"""
import json
from contextlib import nullcontext
import random
import string
import time
import uuid
from datetime import datetime
from urllib.parse import urlsplit

import httpx

from . import assertions as A
from .case_templates import find_variables, render_case, validate_headers
from ..core.config import settings
from .target_policy import check_target


def build_variables(extra: dict | None = None) -> dict:
    """内置变量 + 用户自定义变量。用例里写 {{变量名}} 即可引用。"""
    return {
        "timestamp": str(int(time.time())),
        "datetime": datetime.now().strftime("%Y-%m-%d %H:%M:%S"),
        "today": datetime.now().strftime("%Y-%m-%d"),
        "uuid": uuid.uuid4().hex,
        "random_int": str(random.randint(0, 999999)),
        "random_str": "".join(random.choices(string.ascii_lowercase, k=8)),
        **(extra or {}),
    }


def _full_url(url: str, base_url: str) -> str:
    url = (url or "").strip()
    if url.startswith("http://") or url.startswith("https://"):
        return url
    base = (base_url or "").strip().rstrip("/")
    if not base:
        return url  # 没配 base_url 就按相对地址交给 httpx 报错
    return f"{base}/{url.lstrip('/')}"


def _parse_body(case: dict) -> tuple[str | None, dict | None]:
    """返回 (content, json)。json 优先；纯文本走 content。"""
    body_type = (case.get("body_type") or "none").lower()
    body = case.get("body") or ""
    if body_type == "none" or not body:
        return None, None
    if body_type == "json":
        if not str(body).strip():
            return None, None
        try:
            parsed = json.loads(body)
            return ("null", None) if parsed is None else (None, parsed)
        except json.JSONDecodeError as e:
            raise ValueError(f"JSON Body 格式错误：{e}") from e
    return body, None  # raw 文本


def execute_case(case: dict, base_url: str = "", variables: dict | None = None, *, relative_only: bool = False,
                 client: httpx.Client | None = None) -> dict:
    """执行一条用例，返回统一结构的结果（不落库）。

    case 字段见 ApiCase.to_dict()。返回：
    {"status": success/failed/error, "status_code", "duration_ms",
     "request": {...}, "response": {...}, "assertions": [...],
     "extracted": {"变量名": 值}, "error_message"}

    variables 参数由调用方注入（环境变量 / 前序用例提取的变量），
    优先级高于内置变量，同名可覆盖。
    """
    v = build_variables(variables)
    method = (case.get("method") or "GET").upper()
    url = _full_url(case.get("url"), base_url)

    content = json_data = None
    request_body = ""
    try:
        prepared = render_case(case, v, recursive=True, allow_unquoted=True)
        request_path = (prepared.get("url") or "").strip()
        url = _full_url(request_path, base_url)
        headers = prepared.get("headers") or {}
        params = prepared.get("params") or {}
        parsed_headers = validate_headers(headers)
        request_variables = find_variables({"url": request_path, "headers": headers, "params": params,
                                            "body": prepared["body"] if prepared.get("body_type") != "none" else ""})
        # Unconfigured request placeholders retain the existing literal-value behavior.
        unresolved = (request_variables & v.keys()) | find_variables(prepared["assertions"])
        if unresolved:
            raise ValueError("变量未解析，请检查配置或循环引用：" + "、".join(sorted(unresolved)))
        if relative_only:
            parts = urlsplit(request_path)
            if (not request_path or parts.scheme or parts.netloc or request_path.startswith("//")
                    or "\\" in request_path or "{{" in request_path):
                raise ValueError("命名环境要求使用可解析的相对请求路径，例如 /api/posts")
        content, json_data = _parse_body(prepared)
        if settings.ENV == "prod":
            check_target(url, settings.ALLOWED_TEST_TARGETS)
        if json_data is not None:
            request_body = json.dumps(json_data, ensure_ascii=False)
        elif content is not None:
            request_body = content
        if request_body and (prepared.get("body_type") or "").lower() == "json" and "content-type" not in parsed_headers:
            headers["Content-Type"] = "application/json"
    except (ValueError, TypeError, RecursionError) as e:
        return {
            "status": "error", "status_code": None, "duration_ms": 0, "error_kind": "configuration",
            "request": {"method": method, "url": url},
            "response": {}, "assertions": [], "extracted": {}, "error_message": str(e),
        }

    t0 = time.perf_counter()
    error_message = ""
    error_kind = None
    status_code = None
    resp_headers: dict = {}
    body_text = ""
    json_ok = None
    json_parsed = False
    json_available = False

    try:
        with (nullcontext(client) if client is not None else httpx.Client()) as active_client:
            request_url = httpx.URL(url).copy_merge_params(params) if params else url
            resp = active_client.request(
                method, request_url, headers=headers,
                content=content, json=json_data, timeout=float(case.get("timeout_s") or 10),
            )
            if "cookie" in resp.request.headers:
                headers = {**headers, "Cookie": resp.request.headers["cookie"]}
        duration_ms = int((time.perf_counter() - t0) * 1000)
        status_code = resp.status_code
        resp_headers = dict(resp.headers)
        body_text = resp.text
        try:
            json_ok = resp.json()
            json_available = len(json.dumps(json_ok, allow_nan=False)) < 20000
            json_parsed = True
        except (ValueError, RecursionError):
            json_ok = None
    except (httpx.HTTPError, httpx.InvalidURL, ValueError, TypeError) as e:
        duration_ms = int((time.perf_counter() - t0) * 1000)
        error_message = f"请求失败：{type(e).__name__}: {e}"
        if isinstance(e, httpx.TimeoutException):
            error_kind = "timeout"
        elif isinstance(e, (httpx.InvalidURL, httpx.UnsupportedProtocol, ValueError, TypeError)):
            error_kind = "configuration"
        else:
            error_kind = "request"

    ctx = {
        "status_code": status_code,
        "headers": resp_headers,
        "body_text": body_text,
        "json": json_ok,
        "json_parsed": json_parsed,
        "duration_ms": duration_ms,
    }
    assertion_results = A.run_assertions(prepared["assertions"], ctx)
    extracted = A.extract_variables(prepared["assertions"], ctx)

    if error_message:
        status = "error"
    elif assertion_results and all(a["passed"] for a in assertion_results):
        status = "success"
    else:
        status = "failed"
        error_kind = "assertion" if assertion_results else "missing_assertion"

    return {
        "status": status,
        "status_code": status_code,
        "duration_ms": duration_ms,
        "request": {
            "method": method,
            "url": url,
            "headers": headers,
            "params": params,
            "body": request_body[:5000],
        },
        "response": {
            "status_code": status_code,
            "headers": resp_headers,
            "body": body_text[:20000],
            "json": json_ok if json_available else None,
            "json_available": json_available,
        },
        "assertions": assertion_results,
        "extracted": extracted,
        "error_message": error_message,
        "error_kind": error_kind,
    }


def summarize(results: list[dict]) -> dict:
    """批量结果汇总。"""
    total = len(results)
    success = sum(1 for r in results if r["status"] == "success")
    failed = sum(1 for r in results if r["status"] == "failed")
    error = sum(1 for r in results if r["status"] == "error")
    return {
        "total": total,
        "success": success,
        "failed": failed,
        "error": error,
        "pass_rate": round(success / total * 100, 1) if total else 0.0,
        "total_duration_ms": sum(r.get("duration_ms") or 0 for r in results),
    }

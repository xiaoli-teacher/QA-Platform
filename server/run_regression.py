"""Trigger a saved suite, collect its report and return a CI quality-gate exit code."""
import argparse
import json
import os
from pathlib import Path
import sys
from tempfile import mkstemp
import time

import httpx


class RegressionError(Exception):
    pass


def _data(response):
    response.raise_for_status()
    payload = response.json()
    if not isinstance(payload, dict):
        raise RegressionError("平台返回了无效结果")
    if payload.get("code") != 0 or not isinstance(payload.get("data"), dict):
        raise RegressionError(payload.get("message") or "平台返回了无效结果")
    return payload["data"]


def quality_passed(result, *, min_pass_rate=100, max_failures=0):
    counts = [result.get(key) for key in ("total", "done", "success", "failed", "error")]
    if any(type(value) is not int or value < 0 for value in counts):
        return False
    total, done, success, failed, error = counts
    return (result.get("status") in ("success", "failed") and total > 0 and done == total
            and success + failed + error == total and error == 0 and failed <= max_failures
            and success * 100 / total >= min_pass_rate)


def _get_with_retries(client, path):
    for attempt in range(3):
        try:
            response = client.get(path)
            response.raise_for_status()
            return response
        except (httpx.TransportError, httpx.HTTPStatusError) as exc:
            retryable = isinstance(exc, httpx.TransportError) or exc.response.status_code in (502, 503, 504)
            if not retryable or attempt == 2:
                raise
            time.sleep(0.25 * (attempt + 1))


def _write_atomic(path, content):
    descriptor, temporary = mkstemp(prefix=f".{path.name}.", dir=path.parent)
    try:
        with os.fdopen(descriptor, "w", encoding="utf-8") as output:
            output.write(content)
        os.replace(temporary, path)
    finally:
        Path(temporary).unlink(missing_ok=True)


def _wait_for_batch(client, result, *, timeout, poll_interval):
    deadline = time.monotonic() + timeout
    run_id = result.get("id")
    if type(run_id) is not int or run_id < 1:
        raise RegressionError("平台未返回有效批次号")
    while result.get("status") in ("pending", "running"):
        remaining = deadline - time.monotonic()
        if remaining <= 0:
            raise RegressionError(f"等待批次 #{run_id} 超时，可在平台任务列表继续查看")
        time.sleep(min(poll_interval, remaining))
        try:
            response = client.get(f"batch-runs/{run_id}")
            if response.status_code in (502, 503, 504):
                continue
            result = _data(response)
            if result.get("id") != run_id:
                raise RegressionError("平台返回的批次号与提交的批次不一致")
        except httpx.TransportError:
            continue
    if result.get("status") not in ("success", "failed", "error"):
        raise RegressionError("平台返回了未知批次状态")
    return result


def _finish_regression(client, result, *, min_pass_rate, max_failures, output_dir):
    run_id = result["id"]
    passed = quality_passed(result, min_pass_rate=min_pass_rate, max_failures=max_failures)
    if output_dir is not None:
        root = Path(output_dir)
        root.mkdir(parents=True, exist_ok=True)
        summary = {"batch": result, "quality_gate": {"passed": passed, "min_pass_rate": min_pass_rate,
                                                   "max_failures": max_failures},
                   "artifacts": {"complete": False, "report": f"report-{run_id}.html"}}
        summary_path = root / f"summary-{run_id}.json"
        _write_atomic(summary_path, json.dumps(summary, ensure_ascii=False, indent=2))
        report = _get_with_retries(client, f"batch-runs/{run_id}/report")
        if "text/html" not in report.headers.get("content-type", ""):
            raise RegressionError("平台未返回 HTML 报告")
        _write_atomic(root / f"report-{run_id}.html", report.text)
        summary["artifacts"]["complete"] = True
        _write_atomic(summary_path, json.dumps(summary, ensure_ascii=False, indent=2))
    print(f"批次 #{run_id}，通过 {result.get('success', 0)}/{result.get('total', 0)}，"
          f"失败 {result.get('failed', 0)}，异常 {result.get('error', 0)}，"
          f"门禁{'通过' if passed else '未通过'}", flush=True)
    return 0 if passed else 1


def run_regression(client, project_id, suite_id, *, environment_id=None, timeout=600,
                   poll_interval=2, min_pass_rate=100, max_failures=0, output_dir=None):
    params = {"trigger": "ci"}
    if environment_id is not None:
        params["environment_id"] = environment_id
    result = _data(client.post(f"projects/{project_id}/regression-suites/{suite_id}/run", params=params))
    print(f"CI 回归已提交，批次 #{result.get('id')}", flush=True)
    result = _wait_for_batch(client, result, timeout=timeout, poll_interval=poll_interval)
    return _finish_regression(client, result, min_pass_rate=min_pass_rate, max_failures=max_failures, output_dir=output_dir)


def resume_regression(client, batch_id, *, timeout=600, poll_interval=2,
                      min_pass_rate=100, max_failures=0, output_dir=None):
    result = _data(_get_with_retries(client, f"batch-runs/{batch_id}"))
    if result.get("id") != batch_id:
        raise RegressionError("平台返回的批次号与指定批次不一致")
    result = _wait_for_batch(client, result, timeout=timeout, poll_interval=poll_interval)
    return _finish_regression(client, result, min_pass_rate=min_pass_rate, max_failures=max_failures, output_dir=output_dir)


def main(argv=None):
    parser = argparse.ArgumentParser(description="执行 QA 回归套件，导出报告并判断 CI 质量门禁")
    parser.add_argument("--server-url", required=True, help="QA 平台后端地址，例如 http://127.0.0.1:8000")
    parser.add_argument("--project-id", type=int)
    parser.add_argument("--suite-id", type=int)
    parser.add_argument("--batch-id", type=int, help="等待并导出已有批次的报告")
    parser.add_argument("--environment-id", type=int)
    parser.add_argument("--timeout", type=float, default=600)
    parser.add_argument("--min-pass-rate", type=float, default=100)
    parser.add_argument("--max-failures", type=int, default=0)
    parser.add_argument("--output-dir", default="qa-artifacts")
    args = parser.parse_args(argv)
    if args.batch_id is None:
        if args.project_id is None or args.suite_id is None:
            parser.error("提交回归需要 --project-id 和 --suite-id")
    elif any(value is not None for value in (args.project_id, args.suite_id, args.environment_id)):
        parser.error("--batch-id 与项目、套件和环境参数应分别使用")
    ids = [value for value in (args.project_id, args.suite_id, args.environment_id, args.batch_id) if value is not None]
    if (any(value < 1 for value in ids) or not 0 < args.timeout < float("inf")
            or not 0 <= args.min_pass_rate <= 100 or args.max_failures < 0):
        parser.error("ID 和超时应为正数，通过率应在 0 到 100 之间，允许失败数应为非负整数")
    token = os.environ.get("QA_CI_TOKEN")
    username, password = os.environ.get("QA_CI_USERNAME"), os.environ.get("QA_CI_PASSWORD")
    if not token and not (username and password):
        print("请配置 QA_CI_TOKEN，或 QA_CI_USERNAME 和 QA_CI_PASSWORD 环境变量", file=sys.stderr)
        return 2
    try:
        url = httpx.URL(args.server_url)
        if url.scheme not in ("http", "https") or not url.host or url.username or url.password:
            raise RegressionError("服务地址应为 HTTP(S) 地址，账号凭证请通过环境变量提供")
        with httpx.Client(base_url=args.server_url.rstrip("/") + "/api/v1/", timeout=15, follow_redirects=False) as client:
            if not token:
                token = _data(client.post("auth/login", json={"username": username, "password": password}))["access_token"]
            client.headers["Authorization"] = f"Bearer {token}"
            if args.batch_id is not None:
                return resume_regression(client, args.batch_id, timeout=args.timeout, min_pass_rate=args.min_pass_rate,
                                         max_failures=args.max_failures, output_dir=args.output_dir)
            return run_regression(client, args.project_id, args.suite_id, environment_id=args.environment_id,
                                  timeout=args.timeout, min_pass_rate=args.min_pass_rate,
                                  max_failures=args.max_failures, output_dir=args.output_dir)
    except (RegressionError, httpx.HTTPError, ValueError, KeyError, OSError) as exc:
        message = str(exc) if isinstance(exc, RegressionError) else type(exc).__name__
        print(f"CI 回归未完成，{message}", file=sys.stderr)
        return 2


if __name__ == "__main__":
    raise SystemExit(main())

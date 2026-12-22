"""脚本执行引擎。

在受限命名空间里执行用户的 Python 片段：
- 注入 platform 对象：发 HTTP 请求、读环境变量、打日志
- 捕获 print 输出与 RESULT 变量
- 独立进程 + 超时和输出上限；仅允许管理员执行，不作为不受信代码沙箱

安全说明：仅管理员可执行，脚本仍具备任意 import 能力。
独立进程不构成系统级沙箱，向不受信账号开放前必须配置受限执行节点。
"""
import json
from pathlib import Path
import subprocess
import sys
from tempfile import TemporaryDirectory
import time

import httpx
from .execution_process import run_process, temporary_root
from .target_policy import check_target
from .service_limits import PYTHON_SLOTS, limited

SCRIPT_TIMEOUT_SECONDS = 30


class PlatformAPI:
    """注入给脚本的平台能力对象（platform）。"""

    def __init__(self, project_vars: dict | None = None, allowed_targets: str | None = None):
        # 已合并全局 + 项目级的环境变量（项目级覆盖全局）
        self._vars = project_vars or {}
        self.allowed_targets = allowed_targets

    def var(self, name: str, default: str = "") -> str:
        """读取环境变量，等价于用例里的 {{变量名}}。"""
        return str(self._vars.get(name, default))

    def http(self, url: str, method: str = "GET", headers: dict | None = None,
             params: dict | None = None, json: dict | None = None,
             data=None, timeout: float = 15) -> dict:
        """发起 HTTP 请求，返回 {status_code, json, text}；网络异常直接抛给脚本。"""
        with httpx.Client(timeout=timeout, follow_redirects=False) as client:
            request = client.build_request(
                method.upper(), url, headers=headers, params=params, json=json, data=data,
            )
            for _ in range(21):
                if self.allowed_targets is not None:
                    check_target(str(request.url), self.allowed_targets)
                resp = client.send(request)
                if resp.next_request is None:
                    break
                request = resp.next_request
            else:
                raise httpx.TooManyRedirects("重定向次数过多")
        try:
            body = resp.json()
        except Exception:
            body = None
        return {"status_code": resp.status_code, "json": body, "text": resp.text}

    def log(self, *args) -> None:
        """带 [platform] 前缀打印，和脚本自己的 print 都进输出面板。"""
        print("[platform]", *args)


@limited(PYTHON_SLOTS)
def run_script(code: str, platform: PlatformAPI,
               timeout: int = SCRIPT_TIMEOUT_SECONDS) -> dict:
    """执行一段脚本，返回 {status, output, result, duration_ms, error}。

    status：success 正常结束 / failed 脚本抛异常 / error 超时被强制终止。
    脚本里把要展示的值赋给 RESULT 变量即可（任意可序列化对象）。
    """
    result = {"status": "success", "output": "", "result": None, "duration_ms": 0, "error": ""}
    if len(code) > 20000:
        return {**result, "status": "error", "error": "脚本最多 20000 字符"}
    start = time.monotonic()
    try:
        with TemporaryDirectory(prefix="qa_script_", dir=temporary_root()) as directory:
            source, target = Path(directory) / "input.json", Path(directory) / "result.json"
            source.write_text(json.dumps({"code": code, "variables": platform._vars,
                                          "allowed_targets": platform.allowed_targets}, ensure_ascii=False), encoding="utf-8")
            returncode, output = run_process([sys.executable, "-m", "app.services.script_child", str(target)],
                                             cwd=directory, timeout=max(1, min(timeout, 120)), input_file=source)
            result["output"] = output[:20000]
            if returncode or not target.exists():
                result.update(status="error", error="脚本进程异常退出，请检查执行输出")
            elif target.stat().st_size > 1024 * 1024:
                result.update(status="error", error="脚本结果超过 1 MiB，请减少 RESULT 的数据量")
            else:
                result.update(json.loads(target.read_text(encoding="utf-8")))
    except subprocess.TimeoutExpired:
        result.update(status="error", error=f"执行超时（>{timeout}s），已终止执行进程")
    except (OSError, ValueError) as exc:
        result.update(status="error", error=str(exc))
    result["duration_ms"] = int((time.monotonic() - start) * 1000)
    return result


def safe_json(value):
    """RESULT 可能是任意对象，确保能存进 JSON 列。"""
    try:
        json.dumps(value, allow_nan=False)
        return value
    except Exception:
        return repr(value)

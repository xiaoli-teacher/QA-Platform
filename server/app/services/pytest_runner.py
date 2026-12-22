"""P7 单元测试执行引擎：把平台保存的 pytest 代码写入临时目录并运行。

设计要点：
- subprocess 独立进程运行 pytest，平台主进程不受测试代码副作用影响；
- 用 --junitxml 拿到结构化结果（比解析文本稳），统计 passed/failed/error/skipped；
- 超时保护（默认 30s），防止死循环卡住 Worker；
- 临时目录随用随删，测试文件不落到项目目录。

注意：本函数内部是同步阻塞的，调用方必须用同步路由 def 或丢线程池，
不要在 async 路由里直接调用（否则会阻塞事件循环，参见 P0 LLM bug）。
"""
import subprocess
import sys
import tempfile
import time
import xml.etree.ElementTree as ET
from pathlib import Path
from .execution_process import run_process, temporary_root
from .service_limits import PYTHON_SLOTS, limited

MAX_CODE_CHARS = 20000
MAX_OUTPUT_CHARS = 20000


def _parse_junit(xml_path: Path) -> dict:
    """解析 pytest 生成的 junitxml，返回用例统计。"""
    stats = {"passed": 0, "failed": 0, "errors": 0, "skipped": 0, "total": 0}
    try:
        tree = ET.parse(xml_path)
        root = tree.getroot()
        # pytest 既可能给 <testsuites> 根，也可能直接 <testsuite>
        suites = root.findall("testsuite") if root.tag == "testsuites" else [root]
        for suite in suites:
            for tc in suite.findall("testcase"):
                stats["total"] += 1
                if tc.find("failure") is not None:
                    stats["failed"] += 1
                elif tc.find("error") is not None:
                    stats["errors"] += 1
                elif tc.find("skipped") is not None:
                    stats["skipped"] += 1
                else:
                    stats["passed"] += 1
    except Exception:
        pass
    return stats


@limited(PYTHON_SLOTS)
def run_pytest(code: str, timeout: int = 30) -> dict:
    """在隔离临时目录运行一段 pytest 代码，返回结果摘要 + 完整输出。

    返回 dict：status / passed / failed / errors / skipped / total / duration_ms / output / message
    """
    code = (code or "").strip()
    if not code:
        return {
            "status": "error", "passed": 0, "failed": 0, "errors": 0, "skipped": 0,
            "total": 0, "duration_ms": 0, "output": "", "message": "测试代码不能为空",
        }
    if len(code) > MAX_CODE_CHARS:
        return {
            "status": "error", "passed": 0, "failed": 0, "errors": 0, "skipped": 0,
            "total": 0, "duration_ms": 0, "output": "",
            "message": f"代码超过 {MAX_CODE_CHARS} 字符，请拆分",
        }

    timeout = max(1, min(int(timeout or 30), 120))
    start = time.monotonic()
    with tempfile.TemporaryDirectory(prefix="qa_unit_", dir=temporary_root()) as tmp:
        tmp_path = Path(tmp)
        test_file = tmp_path / "test_unit.py"
        test_file.write_text(code, encoding="utf-8")
        xml_path = tmp_path / "result.xml"

        cmd = [
            sys.executable, "-m", "pytest",
            "-q", "--no-header",
            f"--junitxml={xml_path}",
            str(test_file),
        ]
        try:
            returncode, output = run_process(cmd, cwd=tmp, timeout=timeout)
            stats = _parse_junit(xml_path)
            duration_ms = int((time.monotonic() - start) * 1000)
            has_problem = stats["failed"] > 0 or stats["errors"] > 0
            status = "failed" if has_problem else "success"
            # pytest 退出码 5 = 没收集到用例
            if returncode not in (0, 1) or stats["total"] == 0:
                status = "error"
            return {
                "status": status,
                **stats,
                "duration_ms": duration_ms,
                "output": output[:MAX_OUTPUT_CHARS],
                "message": "",
            }
        except subprocess.TimeoutExpired:
            duration_ms = int((time.monotonic() - start) * 1000)
            return {
                "status": "error", "passed": 0, "failed": 0, "errors": 0, "skipped": 0,
                "total": 0, "duration_ms": duration_ms, "output": "",
                "message": f"执行超时（>{timeout}s），可能存在死循环或耗时操作",
            }
        except Exception as exc:
            duration_ms = int((time.monotonic() - start) * 1000)
            return {
                "status": "error", "passed": 0, "failed": 0, "errors": 0, "skipped": 0,
                "total": 0, "duration_ms": duration_ms, "output": "",
                "message": f"执行引擎异常：{exc.__class__.__name__}: {exc}",
            }

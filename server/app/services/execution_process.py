"""Bounded execution for administrator-supplied Python, not an untrusted-code sandbox."""
import os
from pathlib import Path
import signal
import subprocess
import tempfile
import time

MAX_OUTPUT_BYTES = 1024 * 1024


def temporary_root():
    if os.name == "nt":
        root = Path("D:/codex").resolve()
        for key in ("TMPDIR", "TEMP", "TMP"):
            if not os.environ.get(key):
                continue
            candidate = Path(os.environ[key]).resolve()
            if candidate.is_relative_to(root):
                return candidate
        return root
    return Path(tempfile.gettempdir())


def execution_environment():
    names = ("PATH", "SystemRoot", "WINDIR", "COMSPEC", "PATHEXT", "TEMP", "TMP", "TMPDIR", "LANG", "LC_ALL", "TZ", "SSL_CERT_FILE", "SSL_CERT_DIR")
    env = {name: os.environ[name] for name in names if name in os.environ}
    env.update(PYTHONIOENCODING="utf-8", PYTHONUTF8="1", PYTHONDONTWRITEBYTECODE="1",
               PYTEST_DISABLE_PLUGIN_AUTOLOAD="1", NO_PROXY="*", no_proxy="*",
               PYTHONPATH=str(Path(__file__).resolve().parents[2]))
    env.update(TEMP=str(temporary_root()), TMP=str(temporary_root()), TMPDIR=str(temporary_root()))
    return env


def stop_process(process):
    if os.name == "nt":
        if process.poll() is None:
            try:
                subprocess.run(["taskkill", "/PID", str(process.pid), "/T", "/F"],
                               stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL,
                               creationflags=subprocess.CREATE_NO_WINDOW, timeout=5)
            except (OSError, subprocess.TimeoutExpired):
                pass
    else:
        try:
            os.killpg(process.pid, signal.SIGKILL)
        except ProcessLookupError:
            pass
    if process.poll() is None:
        process.kill()
    process.wait()


def run_process(command, *, cwd, timeout, input_file=None):
    output = Path(cwd) / "execution.log"
    options = ({"creationflags": subprocess.CREATE_NEW_PROCESS_GROUP | subprocess.CREATE_NO_WINDOW}
               if os.name == "nt" else {"start_new_session": True})
    with output.open("wb") as log:
        source = open(input_file, "rb") if input_file else None
        try:
            process = subprocess.Popen(command, cwd=cwd, env=execution_environment(),
                                       stdin=source or subprocess.DEVNULL, stdout=log, stderr=subprocess.STDOUT, **options)
            deadline = time.monotonic() + timeout
            try:
                while process.poll() is None:
                    if time.monotonic() >= deadline:
                        raise subprocess.TimeoutExpired(command, timeout)
                    if output.stat().st_size > MAX_OUTPUT_BYTES:
                        raise ValueError("执行输出超过 1 MiB，已终止任务")
                    time.sleep(0.05)
            finally:
                stop_process(process)
        finally:
            if source:
                source.close()
    if output.stat().st_size > MAX_OUTPUT_BYTES:
        raise ValueError("执行输出超过 1 MiB")
    return process.returncode, output.read_text(encoding="utf-8", errors="replace")

"""PyCharm 一键启动 FastAPI 后端。

用法：在项目树里右键本文件 → Run 'run_server'。
脚本会自动把工作目录切到 server/，避免 import 不到 app 包。
"""
import os
import socket
import sys

BASE_DIR = os.path.dirname(os.path.abspath(__file__))
os.chdir(BASE_DIR)
sys.path.insert(0, BASE_DIR)

import uvicorn  # noqa: E402

if __name__ == "__main__":
    try:
        with socket.create_connection(("127.0.0.1", 8000), timeout=1):
            raise SystemExit("8000 端口已有服务运行，请先关闭旧的 QA 后端或占用该端口的程序，再启动本文件。")
    except OSError:
        pass
    uvicorn.run(
        "app.main:app",
        host="127.0.0.1",
        port=8000,
        reload=True,
    )

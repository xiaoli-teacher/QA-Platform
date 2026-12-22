"""PyCharm 一键启动 Celery Worker（可选）。

需要先启动 Redis（本机或 docker compose up -d redis）。
"""
import os
import sys

BASE_DIR = os.path.dirname(os.path.abspath(__file__))
os.chdir(BASE_DIR)
sys.path.insert(0, BASE_DIR)

from worker.celery_app import celery_app  # noqa: E402

if __name__ == "__main__":
    # Windows 下 prefork 池有已知缺陷（停机时刷 PermissionError/句柄无效），
    # 必须用 solo 或 threads；Linux 正常用 prefork。
    pool_args = ["--pool=solo", "--concurrency=1"] if os.name == "nt" else ["--concurrency=4"]
    celery_app.worker_main(argv=["worker", "--loglevel=info", *pool_args])

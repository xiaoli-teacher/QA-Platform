"""Celery 应用实例。

第一阶段是"骨架占位"：worker 与 Redis broker 的连接已就绪，
业务任务（跑用例、定时回归）在 P2 加入 tasks 后即可执行。

启动：celery -A worker.celery_app worker --loglevel=info
"""
from celery import Celery
from celery.signals import worker_ready

from app.core.config import settings

celery_app = Celery(
    "qa_platform",
    broker=settings.REDIS_URL,       # 消息中间件：Redis
    backend=settings.REDIS_URL,      # 结果存储：Redis
    include=["worker.tasks"],
)

celery_app.conf.update(
    task_serializer="json",
    accept_content=["json"],
    result_serializer="json",
    timezone="Asia/Shanghai",
    enable_utc=False,
    task_track_started=True,           # 任务可见 STARTED 状态，方便前端轮询进度
    task_acks_late=True,               # 任务结束再确认，应用层按批次防止重复执行
    worker_prefetch_multiplier=1,      # 长任务公平分发
)

# Celery Beat 定时调度在 P3 接入测试套件后启用：
# celery_app.conf.beat_schedule = {...}

# P3-C：定时回归 —— 不用独立 Beat 进程，Worker 就绪时拉起内置调度线程。
# 只在 Worker 进程里启动（API 进程不会触发该信号），Windows solo 池同样适用。
@worker_ready.connect
def _start_scheduler(**_):
    import logging

    from .scheduler import start_scheduler_thread

    logging.getLogger("worker.scheduler").setLevel(logging.INFO)
    start_scheduler_thread()

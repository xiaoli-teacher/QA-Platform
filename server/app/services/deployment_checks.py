"""Read-only checks shared by the workbench and deployment CLI."""
from pathlib import Path

from alembic.config import Config
from alembic.migration import MigrationContext
from alembic.script import ScriptDirectory
from sqlalchemy import UniqueConstraint, func, inspect, select, text

from .. import models  # noqa: F401
from ..db.base import Base


def check_database(connection):
    connection.execute(text("SELECT 1"))
    inspector = inspect(connection)
    missing = []
    for table in Base.metadata.sorted_tables:
        if not inspector.has_table(table.name):
            missing.append(table.name)
            continue
        columns = {column["name"] for column in inspector.get_columns(table.name)}
        missing.extend(f"{table.name}.{column.name}" for column in table.columns if column.name not in columns)
        indexes = {index["name"] for index in inspector.get_indexes(table.name)}
        missing.extend(f"{table.name}.{index.name}" for index in table.indexes if index.name not in indexes)
        unique_columns = {tuple(constraint["column_names"]) for constraint in inspector.get_unique_constraints(table.name)}
        unique_columns.update(tuple(index["column_names"]) for index in inspector.get_indexes(table.name) if index["unique"])
        missing.extend(f"{table.name}.{constraint.name}" for constraint in table.constraints
                       if isinstance(constraint, UniqueConstraint) and tuple(column.name for column in constraint.columns) not in unique_columns)
    config = Config(str(Path(__file__).resolve().parents[2] / "alembic.ini"))
    expected = set(ScriptDirectory.from_config(config).get_heads())
    current = set(MigrationContext.configure(connection).get_current_heads())
    return [
        {"name": "数据库结构", "ok": not missing, "detail": "表、字段、索引和唯一约束齐全" if not missing else "缺少 " + "、".join(missing)},
        {"name": "数据库迁移", "ok": current == expected,
         "detail": "已到最新版本" if current == expected else "请运行 python -m alembic upgrade head"},
    ]


def check_deployment(*, check_worker=True):
    from ..core.config import settings
    from ..db.base import engine

    checks = []
    try:
        with engine.connect() as connection:
            checks.extend(check_database(connection))
            if all(check["ok"] for check in checks):
                admins = connection.scalar(select(func.count()).select_from(models.User).where(
                    models.User.is_admin.is_(True), models.User.is_active.is_(True), models.User.approval_status == "approved"))
                checks.append({"name": "管理员初始化", "ok": admins == 1,
                               "detail": "唯一管理员可用" if admins == 1 else "请使用服务器本地 manage_admin.py 检查管理员初始化"})
    except Exception as exc:
        checks.append({"name": "数据库", "ok": False, "detail": f"连接或检查失败（{type(exc).__name__}），请检查后端日志与连接配置"})
    try:
        from redis import Redis

        with Redis.from_url(settings.REDIS_URL, socket_connect_timeout=3, socket_timeout=3) as redis:
            redis.ping()
        checks.append({"name": "Redis", "ok": True, "detail": "连接正常"})
        if check_worker:
            from worker.celery_app import celery_app

            replies = celery_app.control.inspect(timeout=3).ping()
            checks.append({"name": "Worker", "ok": bool(replies), "detail": "在线" if replies else "未收到 Worker 响应"})
    except Exception as exc:
        checks.append({"name": "任务链路", "ok": False, "detail": f"连接失败（{type(exc).__name__}），请检查 Redis 和 Worker"})
    try:
        import jsonschema  # noqa: F401

        checks.append({"name": "契约校验依赖", "ok": True, "detail": "已安装"})
    except ImportError:
        checks.append({"name": "契约校验依赖", "ok": False, "detail": "请安装 server/requirements.txt"})
    return {"ok": all(check["ok"] for check in checks), "checks": checks}

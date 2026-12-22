"""Local MySQL backup and restore into a separate empty database; never exposed by HTTP."""
import argparse
from datetime import datetime, timezone
import os
from pathlib import Path
import re
import shutil
import subprocess
import tempfile
import time

from sqlalchemy import create_engine, inspect
from sqlalchemy.engine import make_url
from sqlalchemy.exc import SQLAlchemyError

from app.core.config import settings


def connection_options(database=None):
    url = make_url(settings.DATABASE_URL)
    if url.get_backend_name() != "mysql":
        raise ValueError("仅支持 MySQL")
    if not re.fullmatch(r"[A-Za-z0-9_]+", database or url.database or ""):
        raise ValueError("数据库名只支持字母、数字和下划线")
    command = [f"--host={url.host or '127.0.0.1'}", f"--port={url.port or 3306}",
               f"--user={url.username}", "--default-character-set=utf8mb4"]
    env = dict(os.environ, MYSQL_PWD=url.password or "")
    return url, command + [database or url.database], env


def backup(directory, keep_days=14):
    directory = Path(directory).resolve(strict=True)
    if not directory.is_dir():
        raise ValueError("备份目标必须是现有目录")
    if keep_days < 1:
        raise ValueError("备份保留天数至少为 1 天")
    client = shutil.which("mysqldump")
    if not client:
        raise ValueError("请先在服务器安装 MySQL 客户端 mysqldump")
    url, arguments, env = connection_options()
    name = f"{url.database}-{datetime.now(timezone.utc):%Y%m%dT%H%M%S%fZ}.sql"
    destination = directory / name
    temporary = None
    try:
        with tempfile.NamedTemporaryFile(dir=directory, prefix=".qa-backup-", delete=False) as output:
            temporary = Path(output.name)
            result = subprocess.run([client, "--single-transaction", "--quick", "--no-tablespaces", "--set-gtid-purged=OFF", *arguments],
                                    env=env, stdout=output, stderr=subprocess.PIPE, timeout=1800)
        if result.returncode:
            raise ValueError("MySQL 备份失败，请检查数据库连接和备份账号权限")
        temporary.chmod(0o600)
        temporary.replace(destination)
        cutoff = time.time() - keep_days * 86400
        pattern = re.compile(re.escape(url.database) + r"-\d{8}T\d{12}Z\.sql")
        for candidate in directory.iterdir():
            if (candidate != destination and not candidate.is_symlink() and candidate.is_file()
                    and pattern.fullmatch(candidate.name) and candidate.resolve().parent == directory
                    and candidate.stat().st_mtime < cutoff):
                candidate.unlink()
                print(f"已清理到期备份：{candidate.name}")
        return destination
    finally:
        if temporary and temporary.exists():
            temporary.unlink()


def restore(source, database, confirmation):
    source = Path(source).resolve(strict=True)
    url, arguments, env = connection_options(database)
    if database != confirmation or database == url.database:
        raise ValueError("恢复仅允许写入不同于当前业务库的空数据库，且需明确确认目标库名")
    client = shutil.which("mysql")
    if not client:
        raise ValueError("请先在服务器安装 MySQL 客户端 mysql")
    engine = create_engine(url.set(database=database))
    try:
        with engine.connect() as connection:
            if inspect(connection).get_table_names():
                raise ValueError("目标数据库不是空库，已拒绝恢复")
    finally:
        engine.dispose()
    with source.open("rb") as input_file:
        result = subprocess.run([client, *arguments], env=env, stdin=input_file,
                                stdout=subprocess.DEVNULL, stderr=subprocess.PIPE, timeout=1800)
    if result.returncode:
        raise ValueError("恢复失败；请检查目标空库权限和备份完整性，确认前不要切换业务连接")


def main():
    parser = argparse.ArgumentParser(description="MySQL 备份与空库恢复演练，不覆盖运行中的业务库")
    commands = parser.add_subparsers(dest="action", required=True)
    save = commands.add_parser("backup")
    save.add_argument("--directory", required=True, help="现有备份目录")
    save.add_argument("--keep-days", type=int, default=14, help="成功备份后保留的天数，默认 14；只清理本工具命名的备份")
    load = commands.add_parser("restore")
    load.add_argument("--file", required=True)
    load.add_argument("--database", required=True, help="预先创建并授权的独立空库")
    load.add_argument("--confirm-database", required=True)
    args = parser.parse_args()
    try:
        if args.action == "backup":
            print(backup(args.directory, args.keep_days))
        else:
            restore(args.file, args.database, args.confirm_database)
            print("已导入独立恢复库，请验收数据后再决定是否切换业务连接")
    except ValueError as exc:
        parser.exit(1, str(exc) + "\n")
    except (OSError, SQLAlchemyError, subprocess.TimeoutExpired) as exc:
        parser.exit(1, f"操作未完成（{type(exc).__name__}），请检查配置、客户端及目标目录\n")


if __name__ == "__main__":
    main()

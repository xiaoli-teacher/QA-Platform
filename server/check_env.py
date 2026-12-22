"""检查实际读取的数据库配置，不输出账号、密码及查询参数。

可从项目根目录执行：python server/check_env.py。
"""
from pathlib import Path

from sqlalchemy.engine import make_url


def describe_database(value: str) -> str:
    try:
        url = make_url(value)
        if url.get_backend_name() == "sqlite":
            return "sqlite（开发/测试配置；项目运行请检查 MySQL 配置）"
        return f"驱动={url.drivername}，主机={url.host}，端口={url.port}，数据库={url.database}"
    except Exception:
        return "连接格式无效（已隐藏原始值）"


if __name__ == "__main__":
    from app.core.config import settings

    print("server/.env 存在:", Path(__file__).with_name(".env").is_file())
    print("实际数据库配置:", describe_database(settings.DATABASE_URL))
    print("运行环境:", settings.ENV)

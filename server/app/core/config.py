"""全局配置（pydantic-settings）。

环境变量优先于 server/.env；开发默认值不适用于生产环境。
"""
from functools import lru_cache
from pathlib import Path
from typing import Literal
from urllib.parse import unquote, urlsplit

from pydantic import model_validator
from pydantic_settings import BaseSettings, SettingsConfigDict
from sqlalchemy.engine import make_url


class Settings(BaseSettings):
    model_config = SettingsConfigDict(
        env_file=Path(__file__).resolve().parents[2] / ".env", env_file_encoding="utf-8", extra="ignore", hide_input_in_errors=True,
    )

    # ---- 应用 ----
    APP_NAME: str = "QA Platform"
    ENV: Literal["dev", "test", "prod"] = "dev"
    API_V1_PREFIX: str = "/api/v1"

    # ---- 安全 ----
    SECRET_KEY: str = "dev-secret-key-change-in-production"
    JWT_ALGORITHM: str = "HS256"
    ACCESS_TOKEN_EXPIRE_MINUTES: int = 720

    # ---- 数据库：dev 默认 SQLite 起步，prod 用 MySQL ----
    DATABASE_URL: str = "sqlite:///./qa.db"

    # ---- Redis（Celery broker / 缓存）----
    REDIS_URL: str = "redis://127.0.0.1:6379/0"

    # ---- CORS：prod 改成前端域名，逗号分隔 ----
    CORS_ORIGINS: str = "*"
    ALLOWED_TEST_TARGETS: str = ""  # Production: comma-separated exact target origins.

    # ---- LLM（知识问答与用例生成）：留空时提示先配置 ----
    LLM_API_BASE: str = ""    # 如 https://api.deepseek.com/v1 或 https://open.bigmodel.cn/api/paas/v4
    LLM_API_KEY: str = ""     # 平台方申请的 key，不要提交到仓库
    LLM_MODEL: str = ""       # 如 deepseek-chat / glm-4-flash
    # 读超时（秒）：推理/思考型模型或长文档要调大，默认 300s
    LLM_TIMEOUT: int = 300
    # 送入 LLM 的最大文档字符数：越小越快、越省 token，默认 8000
    LLM_MAX_CHARS: int = 8000
    # 单次最多生成的测试点数：输出越少越快，默认 20
    LLM_MAX_POINTS: int = 20
    # 是否关闭思考/推理（智谱 GLM 等）：true 时发 thinking={type:disabled}，明显加速
    LLM_THINKING_OFF: bool = False

    @model_validator(mode="after")
    def production_requirements(self):
        if self.ENV != "prod":
            return self
        errors = []
        if len(self.SECRET_KEY) < 32 or self.SECRET_KEY.startswith(("dev-", "replace-")):
            errors.append("SECRET_KEY 需要独立生成且至少 32 字符")
        try:
            database = make_url(self.DATABASE_URL)
            if database.drivername != "mysql+pymysql" or not database.username or not database.database or len(database.password or "") < 12 or (database.password or "").startswith("replace-"):
                errors.append("生产环境必须配置 MySQL/PyMySQL 及至少 12 字符的独立密码")
        except Exception:
            errors.append("MySQL 连接配置不合法")
        redis = urlsplit(self.REDIS_URL)
        if redis.scheme not in ("redis", "rediss") or not redis.hostname or len(unquote(redis.password or "")) < 12 or unquote(redis.password or "").startswith("replace-"):
            errors.append("生产 Redis 必须配置至少 12 字符的独立认证密码")
        origins = [item.strip() for item in self.CORS_ORIGINS.split(",") if item.strip()]
        if not origins or any(not item.startswith("https://") or "*" in item or not urlsplit(item).hostname
                              or urlsplit(item).path not in ("", "/") or urlsplit(item).query or urlsplit(item).fragment
                              or urlsplit(item).username for item in origins):
            errors.append("CORS_ORIGINS 必须填写明确的 HTTPS 前端域名")
        from ..services.target_policy import origin
        try:
            if not self.ALLOWED_TEST_TARGETS.strip():
                raise ValueError("请配置生产环境允许测试的目标")
            for item in self.ALLOWED_TEST_TARGETS.split(","):
                origin(item)
                parsed = urlsplit(item)
                if parsed.path not in ("", "/") or parsed.query or parsed.fragment:
                    raise ValueError("允许列表只支持 origin")
        except ValueError:
            errors.append("ALLOWED_TEST_TARGETS 需要填写明确的目标地址")
        if errors:
            raise ValueError("；".join(errors))
        self.CORS_ORIGINS = ",".join(item.rstrip("/") for item in origins)
        return self

    @property
    def is_sqlite(self) -> bool:
        return self.DATABASE_URL.startswith("sqlite")


@lru_cache
def get_settings() -> Settings:
    return Settings()


settings = get_settings()

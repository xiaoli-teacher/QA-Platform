"""FastAPI 应用工厂。

微服务演进提示：拆分时每个服务保留 create_app 的写法，
把 api_v1 换成自己领域的 router，公共的 core/db 包抽成共享库。
"""
from contextlib import asynccontextmanager

from fastapi import FastAPI
from fastapi.middleware.cors import CORSMiddleware

from .api.v1 import api_v1
from .core.config import settings
from .core.exceptions import register_exception_handlers


@asynccontextmanager
async def lifespan(app: FastAPI):
    from .db.base import engine

    print(f"[QA Platform] database dialect: {engine.dialect.name}")
    # 启动钩子：建表（dev 兜底；prod 走 alembic 迁移，见 README）
    if settings.ENV == "dev":
        from .db.base import Base
        from . import models  # noqa: F401  导入才会注册模型

        Base.metadata.create_all(engine)
    yield
    # 关闭钩子（预留：释放连接池、停 Celery producer 等）


def create_app() -> FastAPI:
    app = FastAPI(
        title=settings.APP_NAME,
        version="0.1.0",
        description="测试平台后端，提供用例管理、多环境执行、数据驱动生成、异步回归、报告与知识问答。",
        lifespan=lifespan,
        docs_url="/docs",          # Swagger UI
        openapi_url="/openapi.json",
    )

    app.add_middleware(
        CORSMiddleware,
        allow_origins=[o.strip() for o in settings.CORS_ORIGINS.split(",")],
        allow_credentials=True,
        allow_methods=["*"],
        allow_headers=["*"],
    )

    register_exception_handlers(app)
    app.include_router(api_v1, prefix=settings.API_V1_PREFIX)

    @app.get("/health", tags=["运维"])
    def health():
        return {"status": "ok", "service": settings.APP_NAME, "env": settings.ENV}

    return app


app = create_app()

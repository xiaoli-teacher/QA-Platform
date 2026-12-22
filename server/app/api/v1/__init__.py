"""API v1 路由汇总。

微服务演进提示：这里每个子路由对应一个未来可独立部署的服务，
拆分时把对应 router + service + models 迁出去即可。
"""
from fastapi import APIRouter

from . import auth, batch_runs, cases, doc_import, env_vars, environments, openapi_import, ops, projects, protocol_cases, qa, regression_suites, reports, schedules, scripts, stats, test_tools, unit_tests
from . import admin, datasets

api_v1 = APIRouter()
api_v1.include_router(auth.router)
api_v1.include_router(admin.router)
api_v1.include_router(ops.router)
api_v1.include_router(projects.router)
api_v1.include_router(cases.router)
api_v1.include_router(datasets.router)
api_v1.include_router(openapi_import.router)
api_v1.include_router(env_vars.router)
api_v1.include_router(environments.router)
api_v1.include_router(batch_runs.router)
api_v1.include_router(schedules.router)
api_v1.include_router(regression_suites.router)
api_v1.include_router(stats.router)
api_v1.include_router(reports.router)
api_v1.include_router(scripts.router)
api_v1.include_router(doc_import.router)
api_v1.include_router(qa.router)
api_v1.include_router(test_tools.router)
api_v1.include_router(protocol_cases.router)
api_v1.include_router(unit_tests.router)

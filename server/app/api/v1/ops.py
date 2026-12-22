"""运维/诊断接口。"""
from fastapi import APIRouter, Depends

from ...core.exceptions import BizError
from ...core.response import ok
from ..deps import get_admin_user

router = APIRouter(prefix="/ops", tags=["运维"])


@router.get("/deployment-check")
def deployment_check(_=Depends(get_admin_user)):
    from ...services.deployment_checks import check_deployment

    return ok(check_deployment())


@router.post("/celery-ping")
def celery_ping(_=Depends(get_admin_user)):
    """触发一次 Celery ping 任务，验证 Redis + Worker 链路是否打通。"""
    try:
        from worker.tasks import ping

        result = ping.apply_async().get(timeout=10)
    except Exception as exc:  # Redis 未启动 / Worker 未运行 都会走到这里
        raise BizError(
            f"Celery 链路异常：{exc.__class__.__name__}: {exc}",
            code=2,
            http_status=503,
        )
    return ok(result, message="Worker 链路正常")

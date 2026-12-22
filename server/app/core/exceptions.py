"""全局异常处理。

业务代码只管 raise BizError(...)，前端拿到的错误格式永远一致。
"""
import logging
import traceback

from fastapi import FastAPI, Request, status
from fastapi.encoders import jsonable_encoder
from fastapi.exceptions import RequestValidationError
from fastapi.responses import JSONResponse
from starlette.exceptions import HTTPException as StarletteHTTPException

from .response import fail

logger = logging.getLogger("qa-platform")


class BizError(Exception):
    """业务异常：raise BizError("用户名已存在") 即可。"""

    def __init__(self, message: str = "参数错误", code: int = 1, http_status: int = 400):
        self.message = message
        self.code = code
        self.http_status = http_status
        super().__init__(message)


def register_exception_handlers(app: FastAPI) -> None:
    @app.exception_handler(BizError)
    async def _biz_error(request: Request, exc: BizError):
        return fail(exc.message, exc.code, exc.http_status)

    @app.exception_handler(RequestValidationError)
    async def _validation_error(request: Request, exc: RequestValidationError):
        # 取第一条错误，信息对人友好
        errors = [{key: value for key, value in error.items() if key != "input"} for error in exc.errors()]
        first = errors[0] if errors else {}
        loc = ".".join(str(x) for x in first.get("loc", []) if x not in ("body", "query", "path"))
        msg = f"参数校验失败：{loc} {first.get('msg', '')}" if loc else "参数校验失败"
        return JSONResponse(
            status_code=status.HTTP_422_UNPROCESSABLE_ENTITY,
            content=jsonable_encoder({"code": 422, "message": msg, "data": errors}),
        )

    @app.exception_handler(StarletteHTTPException)
    async def _http_error(request: Request, exc: StarletteHTTPException):
        messages = {404: "接口不存在", 405: "请求方法不被允许"}
        return fail(messages.get(exc.status_code, str(exc.detail)), exc.status_code, exc.status_code)

    @app.exception_handler(Exception)
    async def _unhandled(request: Request, exc: Exception):
        logger.error("未捕获异常: %s %s (%s)\n%s", request.method, request.url.path,
                     type(exc).__name__, "".join(traceback.format_tb(exc.__traceback__)))
        return fail("服务器内部错误", 500, 500)

"""统一响应构造器。

响应固定为 {"code": int, "message": str, "data": ...}，code=0 成功。
"""
from fastapi.responses import JSONResponse


def ok(data=None, message: str = "ok"):
    return {"code": 0, "message": message, "data": data}


def fail(message: str, code: int = 1, http_status: int = 400, data=None):
    return JSONResponse(
        status_code=http_status,
        content={"code": code, "message": message, "data": data},
    )

"""Small per-process limits for expensive operations; the proxy adds request limits."""
from functools import wraps
from threading import BoundedSemaphore

from ..core.exceptions import BizError

PYTHON_SLOTS = BoundedSemaphore(2)
PDF_SLOTS = BoundedSemaphore(1)
LLM_SLOTS = BoundedSemaphore(2)


def limited(semaphore):
    def decorate(function):
        @wraps(function)
        def call(*args, **kwargs):
            if not semaphore.acquire(blocking=False):
                raise BizError("执行资源繁忙，请稍后重试", code=429, http_status=429)
            try:
                return function(*args, **kwargs)
            finally:
                semaphore.release()
        return call
    return decorate

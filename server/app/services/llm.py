"""LLM 客户端：OpenAI 兼容 /chat/completions，httpx 直调（不引 openai 库）。

配置读取 .env 的 LLM_* （config.py）。DeepSeek / 智谱 / 通义等 OpenAI 兼容接口均可用。

排障要点：
- ReadTimeout 表示请求已发出、服务商可能已计费，但读超时内没拿到完整响应。
  常见原因：思考/推理模型慢、文档过长、要求生成条数过多。对应调大 LLM_TIMEOUT、
  调小 LLM_MAX_CHARS / LLM_MAX_POINTS，或开启 LLM_THINKING_OFF。
- 推理型模型可能把正文放在 reasoning_content 而非 content，这里做兜底提取。
"""
import asyncio
import json
import re
import time

import httpx

from ..core.config import settings
from ..core.exceptions import BizError
from .service_limits import LLM_SLOTS, limited


def llm_configured() -> bool:
    return bool(settings.LLM_API_BASE and settings.LLM_API_KEY and settings.LLM_MODEL)


def _extract_content(data: dict) -> str:
    """从 chat/completions 响应里取正文，兼容推理模型的 reasoning_content。"""
    try:
        msg = data["choices"][0]["message"]
    except (KeyError, IndexError, TypeError) as exc:
        raise BizError(f"LLM 响应结构异常：{exc}", code=3, http_status=502) from exc
    content = msg.get("content")
    if content:
        return content
    # 部分推理模型把正文放 reasoning_content
    reasoning = msg.get("reasoning_content") or msg.get("reasoning")
    if reasoning:
        return reasoning
    raise BizError("LLM 返回内容为空（模型可能只输出了思考过程，试试关闭思考或换非推理模型）",
                   code=3, http_status=502)


@limited(LLM_SLOTS)
def chat(messages: list[dict], temperature: float = 0.3, timeout: float | None = None,
         json_mode: bool = False) -> str:
    """调 LLM，返回回复文本。未配置 / 调用失败抛 BizError（HTTP 5xx 由路由层统一处理）。"""
    if not llm_configured():
        raise BizError(
            "未配置 LLM：请在 server/.env 填写 LLM_API_BASE / LLM_API_KEY / LLM_MODEL 后重启后端",
            code=3, http_status=503,
        )
    timeout = timeout if timeout is not None else float(settings.LLM_TIMEOUT)
    url = settings.LLM_API_BASE.rstrip("/") + "/chat/completions"
    payload: dict = {
        "model": settings.LLM_MODEL,
        "messages": messages,
        "temperature": temperature,
    }
    if json_mode:
        payload["response_format"] = {"type": "json_object"}
    # 关闭思考/推理（智谱 GLM 等支持），显著加速
    if settings.LLM_THINKING_OFF:
        payload["thinking"] = {"type": "disabled"}
    headers = {"Authorization": f"Bearer {settings.LLM_API_KEY}"}

    start = time.monotonic()
    try:
        with httpx.Client(timeout=timeout) as client:
            resp = client.post(url, json=payload, headers=headers)
        resp.raise_for_status()
        data = resp.json()
        content = _extract_content(data)
        return content
    except httpx.ReadTimeout as exc:
        elapsed = int((time.monotonic() - start) * 1000)
        raise BizError(
            f"LLM 读超时（等待 {elapsed / 1000:.0f}s，LLM_TIMEOUT={timeout:.0f}s）。"
            "请求已送达服务商、可能已计费但未拿到结果。建议：把 .env 的 LLM_TIMEOUT 调大、"
            "LLM_MAX_CHARS/LLM_MAX_POINTS 调小，或设 LLM_THINKING_OFF=true 关闭思考",
            code=3, http_status=504,
        ) from exc
    except httpx.HTTPStatusError as exc:
        detail = exc.response.text[:300]
        raise BizError(f"LLM 接口返回错误 {exc.response.status_code}: {detail}",
                       code=3, http_status=502) from exc
    except BizError:
        raise
    except Exception as exc:
        raise BizError(f"LLM 调用失败：{exc.__class__.__name__}: {exc}",
                       code=3, http_status=502) from exc


async def achat(messages: list[dict], temperature: float = 0.3, timeout: float | None = None,
                json_mode: bool = False) -> str:
    """chat 的异步版本：把同步阻塞的 httpx 请求丢进线程池执行。

    FastAPI 的 async 路由运行在事件循环上；若直接在 async 路由里调用同步 chat()，
    LLM 生成期间（几十秒到几分钟）事件循环会被完全占满，导致项目列表、登录等
    其他接口全部排队卡死，前端表现为"一切屏整个项目就 G 了"。用 to_thread 后
    阻塞调用在独立线程，事件循环可继续处理其他请求。
    """
    return await asyncio.to_thread(
        chat, messages, temperature=temperature, timeout=timeout, json_mode=json_mode
    )


@limited(LLM_SLOTS)
def probe(timeout: float = 30.0) -> dict:
    """连通性自检：发一条极短请求，返回耗时与回复预览，用于排查配置是否正确。"""
    if not llm_configured():
        raise BizError("未配置 LLM，请在 server/.env 填写 LLM_* 三项", code=3, http_status=503)
    url = settings.LLM_API_BASE.rstrip("/") + "/chat/completions"
    payload = {
        "model": settings.LLM_MODEL,
        "messages": [{"role": "user", "content": "只回复两个字：正常"}],
        "temperature": 0,
    }
    if settings.LLM_THINKING_OFF:
        payload["thinking"] = {"type": "disabled"}
    headers = {"Authorization": f"Bearer {settings.LLM_API_KEY}"}
    start = time.monotonic()
    try:
        with httpx.Client(timeout=timeout) as client:
            resp = client.post(url, json=payload, headers=headers)
        resp.raise_for_status()
        content = _extract_content(resp.json())
        return {
            "ok": True,
            "model": settings.LLM_MODEL,
            "elapsed_ms": int((time.monotonic() - start) * 1000),
            "reply": (content or "")[:80],
        }
    except Exception as exc:
        return {
            "ok": False,
            "model": settings.LLM_MODEL,
            "elapsed_ms": int((time.monotonic() - start) * 1000),
            "error": f"{exc.__class__.__name__}: {exc}"[:300],
        }


def extract_json(text: str):
    """从 LLM 回复中提取 JSON：容忍 ```json 包裹、前后多余文字。"""
    raw = (text or "").strip()
    m = re.search(r"```(?:json)?\s*(.+?)```", raw, re.S)
    if m:
        raw = m.group(1).strip()
    try:
        return json.loads(raw)
    except Exception:
        pass
    for start_ch, end_ch in (("[", "]"), ("{", "}")):
        s, e = raw.find(start_ch), raw.rfind(end_ch)
        if s != -1 and e > s:
            try:
                return json.loads(raw[s:e + 1])
            except Exception:
                continue
    raise BizError("LLM 返回内容无法解析为 JSON，请重试或更换模型", code=3, http_status=502)

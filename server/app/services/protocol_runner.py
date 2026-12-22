"""协议执行引擎：TCP / UDP / WebSocket / 自定义二进制报文（游戏测试方向）。

设计要点：
- payload_type=text 用 UTF-8 编解码；=hex 用十六进制字节（支持空格/逗号分隔）
- 断言类型：contains / equals / regex / hex_contains / none
- 独立线程 + 超时保护，防止 recv 阻塞卡死 API
- WebSocket 依赖 websockets 包（uvicorn[standard] 已带）；缺失时给友好报错

安全说明：仅连接用户在用例里显式填写的目标地址，面向内部测试平台。
"""
import re
import socket
import threading
import time
import traceback

DEFAULT_TIMEOUT = 5
MAX_RECV = 65536


def encode_payload(payload: str, payload_type: str) -> bytes:
    """把报文文本编码为字节。hex 模式容忍空格、逗号、0x 前缀。"""
    payload = payload or ""
    if payload_type == "hex":
        cleaned = re.sub(r"0x|,|\s", "", payload)
        if len(cleaned) % 2 != 0:
            raise ValueError("hex 报文长度必须为偶数（每两个字符一个字节）")
        try:
            return bytes.fromhex(cleaned)
        except ValueError as exc:
            raise ValueError(f"hex 报文含非法字符：{exc}") from exc
    return payload.encode("utf-8", errors="replace")


def decode_payload(data: bytes, payload_type: str) -> str:
    """把收到的字节按展示模式转成字符串。"""
    if not data:
        return ""
    if payload_type == "hex":
        return data.hex(sep=" ").upper()
    return data.decode("utf-8", errors="replace")


def _recv_until_quiet(sock: socket.socket, timeout: float, first_wait: float = 0.3) -> bytes:
    """收包：读到超时或碰到明显静默期即返回，兼容服务端连续发多个包。"""
    sock.settimeout(first_wait)
    chunks = []
    try:
        while True:
            buf = sock.recv(MAX_RECV)
            if not buf:
                break
            chunks.append(buf)
            sock.settimeout(0.15)  # 后续包间隔短，收尾更快
    except socket.timeout:
        pass
    return b"".join(chunks)


def _send_tcp(cfg: dict, raw: bytes, timeout: float) -> bytes:
    with socket.create_connection((cfg["host"], cfg["port"]), timeout=timeout) as sock:
        sock.settimeout(timeout)
        if raw:
            sock.sendall(raw)
        else:
            # 没填报文时只连一下，读服务端主动推送（如欢迎语）
            pass
        return _recv_until_quiet(sock, timeout)


def _send_udp(cfg: dict, raw: bytes, timeout: float) -> bytes:
    with socket.socket(socket.AF_INET, socket.SOCK_DGRAM) as sock:
        sock.settimeout(timeout)
        sock.sendto(raw, (cfg["host"], cfg["port"]))
        data, _ = sock.recvfrom(MAX_RECV)
        return data


def _send_ws(cfg: dict, raw: bytes, payload_type: str, timeout: float) -> bytes:
    try:
        from websockets.sync.client import connect
    except ImportError as exc:  # pragma: no cover - 取决于环境是否装 websockets
        raise RuntimeError("WebSocket 执行需要 websockets 包，请 pip install websockets") from exc

    # WS 传文本帧：hex 模式发的是字节，统一按文本/二进制原样发送
    message = raw if payload_type == "hex" else raw.decode("utf-8", errors="replace")
    scheme = "wss" if cfg.get("secure") else "ws"
    path = cfg.get("path") or "/"
    if not path.startswith("/"):
        path = "/" + path
    uri = f"{scheme}://{cfg['host']}:{cfg['port']}{path}"
    with connect(uri, open_timeout=timeout, close_timeout=timeout) as ws:
        if message:
            ws.send(message)
        reply = ws.recv(timeout=timeout)
        if isinstance(reply, str):
            return reply.encode("utf-8")
        return reply


def check_assertion(received: bytes, payload_type: str, assert_type: str, expected: str):
    """返回 (是否通过, 可读信息)。"""
    assert_type = (assert_type or "none").lower()
    if assert_type == "none":
        return True, "未设置断言，收到响应即视为通过" if received else "未收到响应"
    expected = expected or ""
    if assert_type == "hex_contains":
        target = encode_payload(expected, "hex")
        ok = target in received
        info = f"响应字节中{'包含' if ok else '不包含'} {target.hex().upper()}"
        return ok, info
    text = decode_payload(received, payload_type)
    if assert_type == "equals":
        ok = text == expected
    elif assert_type == "regex":
        try:
            ok = re.search(expected, text, re.S) is not None
        except re.error as exc:
            return False, f"正则表达式非法：{exc}"
    else:  # contains 兜底
        ok = expected in text
    info = f"{'匹配' if ok else '不匹配'}断言[{assert_type}]: {expected[:120]}"
    return ok, info


def run_protocol(cfg: dict, timeout: int = DEFAULT_TIMEOUT) -> dict:
    """执行一条协议用例，返回结构化结果。

    cfg: protocol/host/port/path/payload/payload_type/assert_type/expected
    result: status(success/failed/error), sent, received, assert_msg, error, duration_ms, error_type
    """
    timeout = max(1, min(int(timeout or DEFAULT_TIMEOUT), 60))
    protocol = (cfg.get("protocol") or "TCP").upper()
    payload_type = (cfg.get("payload_type") or "text").lower()

    result = {
        "status": "success", "sent": "", "received": "", "assert_msg": "",
        "error": "", "duration_ms": 0, "error_type": "",
    }

    try:
        raw = encode_payload(cfg.get("payload") or "", payload_type)
    except Exception as exc:
        result.update(status="error", error_type="报文编码失败", error=str(exc))
        return result
    result["sent"] = decode_payload(raw, payload_type)

    holder: dict = {"received": b"", "exc": None}

    def _target():
        try:
            if protocol == "TCP":
                holder["received"] = _send_tcp(cfg, raw, timeout)
            elif protocol == "UDP":
                holder["received"] = _send_udp(cfg, raw, timeout)
            elif protocol in ("WS", "WEBSOCKET"):
                holder["received"] = _send_ws(cfg, raw, payload_type, timeout)
            else:
                raise ValueError(f"不支持的协议类型：{protocol}")
        except BaseException:  # noqa: BLE001 - 执行引擎要兜住一切并回传
            holder["exc"] = traceback.format_exc(limit=8)

    start = time.monotonic()
    t = threading.Thread(target=_target, daemon=True)
    t.start()
    t.join(timeout + 2)  # 比 socket 超时略宽裕，留线程收尾时间
    result["duration_ms"] = int((time.monotonic() - start) * 1000)

    if t.is_alive():
        result.update(status="error", error_type="执行超时",
                      error=f"执行超过 {timeout}s 仍未结束，已放弃等待")
        return result
    if holder["exc"]:
        result.update(status="error", error_type="连接/收发异常", error=holder["exc"][-2000:])
        return result

    received = holder["received"]
    result["received"] = decode_payload(received, payload_type)
    ok, info = check_assertion(received, payload_type, cfg.get("assert_type"), cfg.get("expected") or "")
    result["assert_msg"] = info
    if not ok:
        result["status"] = "failed"
    return result

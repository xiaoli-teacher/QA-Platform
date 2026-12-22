"""Exact administrator-configured target origins; cloud egress rules remain necessary."""
import ipaddress
import socket
from urllib.parse import urlsplit

PORTS = {"http": 80, "https": 443, "ws": 80, "wss": 443}


def origin(value):
    parsed = urlsplit(value.strip())
    if parsed.scheme not in (*PORTS, "tcp", "udp") or not parsed.hostname or parsed.username or parsed.password:
        raise ValueError("测试目标必须是无账号密码的完整地址")
    port = parsed.port or PORTS.get(parsed.scheme)
    if not port or not 1 <= port <= 65535:
        raise ValueError("测试目标端口不合法")
    return parsed.scheme, parsed.hostname.rstrip(".").lower(), port


def check_target(value, allowed):
    target = origin(value)
    if target not in {origin(item) for item in allowed.split(",") if item.strip()}:
        raise ValueError("该测试目标未列入服务器允许列表，请联系管理员配置 ALLOWED_TEST_TARGETS")
    try:
        addresses = socket.getaddrinfo(target[1], target[2], type=socket.SOCK_STREAM)
    except OSError as exc:
        raise ValueError("测试目标域名解析失败") from exc
    for _, _, _, _, address in addresses:
        ip = ipaddress.ip_address(address[0].split("%")[0])
        if ip.version == 6 and ip.ipv4_mapped:
            ip = ip.ipv4_mapped
        if ip.is_link_local or ip.is_multicast or ip.is_unspecified or ip.is_reserved:
            raise ValueError("禁止连接云元数据或保留地址")

"""P6 协议测试：执行引擎（真实本地 TCP/UDP echo）+ 用例 CRUD + 运行历史。"""
from .conftest import register_and_login
import socket
import sys
import threading
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

from app.db.base import get_db
from app.main import app
from app.models.project import Project
from app.services.protocol_runner import (
    check_assertion, decode_payload, encode_payload, run_protocol,
)


def _token(client, username="proto_user"):
    r = register_and_login(client, json={"username": username, "password": "test123"})
    if r.status_code not in (200, 201):
        r = client.post("/api/v1/auth/login", json={"username": username, "password": "test123"})
    return r.json()["data"]["access_token"]


def _db(client):
    return next(app.dependency_overrides[get_db]())


def _echo_server(sock, stop):
    """收到什么回什么，加一个固定前缀便于断言。"""
    sock.settimeout(0.3)
    while not stop.is_set():
        try:
            if sock.type == socket.SOCK_STREAM:
                conn, _ = sock.accept()
                with conn:
                    conn.settimeout(0.5)
                    data = conn.recv(65536)
                    conn.sendall(b"ECHO:" + data)
            else:
                data, addr = sock.recvfrom(65536)
                sock.sendto(b"ECHO:" + data, addr)
        except socket.timeout:
            continue
        except OSError:
            break


def _start_tcp_echo():
    s = socket.socket(socket.AF_INET, socket.SOCK_STREAM)
    s.setsockopt(socket.SOL_SOCKET, socket.SO_REUSEADDR, 1)
    s.bind(("127.0.0.1", 0))
    s.listen(5)
    stop = threading.Event()
    th = threading.Thread(target=_echo_server, args=(s, stop), daemon=True)
    th.start()
    return s, stop, s.getsockname()[1]


def _start_udp_echo():
    s = socket.socket(socket.AF_INET, socket.SOCK_DGRAM)
    s.bind(("127.0.0.1", 0))
    stop = threading.Event()
    th = threading.Thread(target=_echo_server, args=(s, stop), daemon=True)
    th.start()
    return s, stop, s.getsockname()[1]


def test_encode_decode_payload():
    assert encode_payload("AB CD,0xEF", "hex") == bytes.fromhex("ABCDEF")
    assert decode_payload(bytes.fromhex("abcdef"), "hex") == "AB CD EF"
    assert encode_payload("你好", "text") == "你好".encode("utf-8")
    assert decode_payload("你好".encode(), "text") == "你好"
    try:
        encode_payload("ABC", "hex")
        assert False, "奇数长度 hex 应报错"
    except ValueError:
        pass


def test_check_assertion():
    raw = b"HTTP/1.1 200 OK hello"
    assert check_assertion(raw, "text", "contains", "200 OK")[0] is True
    assert check_assertion(raw, "text", "contains", "404")[0] is False
    assert check_assertion(b"abc", "text", "equals", "abc")[0] is True
    assert check_assertion(b"abc", "text", "regex", r"a.c")[0] is True
    assert check_assertion(bytes.fromhex("deadbeef"), "hex", "hex_contains", "DE AD")[0] is True
    assert check_assertion(b"anything", "text", "none", "")[0] is True


def test_run_protocol_tcp_and_udp_real():
    srv, stop, port = _start_tcp_echo()
    try:
        cfg = {
            "protocol": "TCP", "host": "127.0.0.1", "port": port, "path": "",
            "payload": "ping", "payload_type": "text", "assert_type": "contains", "expected": "ECHO:ping",
        }
        r = run_protocol(cfg, timeout=3)
        assert r["status"] == "success", r
        assert "ECHO:ping" in r["received"]
        assert r["duration_ms"] >= 0
    finally:
        stop.set()
        srv.close()

    srv, stop, port = _start_udp_echo()
    try:
        cfg = {
            "protocol": "UDP", "host": "127.0.0.1", "port": port, "path": "",
            "payload": "7F", "payload_type": "hex", "assert_type": "hex_contains", "expected": "45 43 48 4F",
        }
        r = run_protocol(cfg, timeout=3)
        assert r["status"] == "success", r
        assert r["received"].startswith("45 43 48 4F"), r
    finally:
        stop.set()
        srv.close()


def test_protocol_case_crud_and_run(client):
    token = _token(client, username="proto_crud")
    h = {"Authorization": f"Bearer {token}"}
    db = _db(client)
    p = Project(name="协议项目", base_url="http://x")
    db.add(p)
    db.commit()
    db.refresh(p)

    # 创建一个连不通的地址，验证 error 状态也能落库
    r = client.post(f"/api/v1/projects/{p.id}/protocol-cases", json={
        "name": "不可达测试", "protocol": "TCP", "host": "127.0.0.1", "port": 1,
        "payload": "x", "assert_type": "contains", "expected": "y", "timeout": 1,
    }, headers=h)
    assert r.json()["code"] == 0, r.json()
    cid = r.json()["data"]["id"]

    lst = client.get(f"/api/v1/projects/{p.id}/protocol-cases", headers=h).json()["data"]
    assert len(lst) == 1

    detail = client.get(f"/api/v1/protocol-cases/{cid}", headers=h).json()["data"]
    assert detail["payload"] == "x"

    upd = client.put(f"/api/v1/protocol-cases/{cid}", json={
        "name": "改过的用例", "protocol": "UDP", "host": "127.0.0.1", "port": 2,
        "payload": "AA", "payload_type": "hex", "assert_type": "none", "expected": "",
        "timeout": 1, "enabled": False, "description": "", "path": "",
    }, headers=h)
    assert upd.json()["code"] == 0
    assert upd.json()["data"]["protocol"] == "UDP"

    run = client.post(f"/api/v1/protocol-cases/{cid}/run", json={}, headers=h).json()["data"]
    assert run["status"] == "error"
    assert run["run_id"] > 0

    runs = client.get(f"/api/v1/protocol-cases/{cid}/runs", headers=h).json()["data"]
    assert len(runs) == 1
    assert runs[0]["status"] == "error"

    deleted = client.delete(f"/api/v1/protocol-cases/{cid}", headers=h)
    assert deleted.json()["code"] == 0
    assert client.get(f"/api/v1/projects/{p.id}/protocol-cases", headers=h).json()["data"] == []

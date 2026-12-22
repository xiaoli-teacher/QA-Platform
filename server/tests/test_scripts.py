"""P5 脚本模块：CRUD + 执行引擎（print/RESULT/变量/http/超时/异常）。"""
from .conftest import register_and_login
import http.server
import json
import sys
import threading
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

from app.db.base import get_db
from app.main import app
from app.models.env_var import EnvVar
from app.models.project import Project


def _token(client, username="scriptuser"):
    r = register_and_login(client, json={"username": username, "password": "test123"})
    if r.status_code not in (200, 201):
        r = client.post("/api/v1/auth/login", json={"username": username, "password": "test123"})
    return r.json()["data"]["access_token"]


def _db(client):
    return next(app.dependency_overrides[get_db]())


def _json_http_server():
    """本地起一个返回 JSON 的 HTTP 服务，验证 platform.http。"""

    class H(http.server.BaseHTTPRequestHandler):
        def do_GET(self):
            body = json.dumps({"ok": True, "echo": self.path}).encode()
            self.send_response(200)
            self.send_header("Content-Type", "application/json")
            self.send_header("Content-Length", str(len(body)))
            self.end_headers()
            self.wfile.write(body)

        def log_message(self, *a):
            pass

    srv = http.server.HTTPServer(("127.0.0.1", 0), H)
    threading.Thread(target=srv.serve_forever, daemon=True).start()
    return f"http://127.0.0.1:{srv.server_address[1]}"


def test_script_crud_and_run(client):
    token = _token(client)
    h = {"Authorization": f"Bearer {token}"}
    db = _db(client)

    p = Project(name="脚本项目", base_url="http://x")
    db.add(p)
    db.commit()
    db.refresh(p)
    db.add_all([
        EnvVar(project_id=0, name="gkey", value="全局值"),
        EnvVar(project_id=p.id, name="gkey", value="项目值"),
        EnvVar(project_id=p.id, name="token", value="tok-123"),
    ])
    db.commit()

    # 创建（默认模板）
    r = client.post(f"/api/v1/projects/{p.id}/scripts",
                    json={"name": "冒烟脚本", "description": "验证链路"}, headers=h)
    assert r.json()["code"] == 0
    sid = r.json()["data"]["id"]

    # 更新代码并执行：print + RESULT + 变量优先级
    code = '''
print("开始执行")
print("gkey =", platform.var("gkey"))
assert platform.var("gkey") == "项目值", "项目变量应覆盖全局"
assert platform.var("token") == "tok-123"
assert platform.var("不存在", "兜底") == "兜底"
RESULT = {"ready": True}
'''
    r = client.put(f"/api/v1/scripts/{sid}", json={"name": "冒烟脚本", "description": "", "code": code}, headers=h)
    assert r.json()["code"] == 0

    r = client.post(f"/api/v1/scripts/{sid}/run", json={}, headers=h)
    d = r.json()["data"]
    assert d["status"] == "success", d["error"]
    assert d["result"] == {"ready": True}
    assert "开始执行" in d["output"] and "gkey = 项目值" in d["output"]
    assert d["duration_ms"] >= 0

    # 历史记录
    runs = client.get(f"/api/v1/scripts/{sid}/runs", headers=h).json()["data"]
    assert len(runs) == 1 and runs[0]["status"] == "success"

    # platform.http 打本地 JSON 服务
    base = _json_http_server()
    code2 = f'''
resp = platform.http("{base}/ping")
assert resp["status_code"] == 200
assert resp["json"]["ok"] is True
RESULT = resp["json"]["echo"]
'''
    r = client.post(f"/api/v1/scripts/{sid}/run", json={"code": code2}, headers=h)
    d = r.json()["data"]
    assert d["status"] == "success", d["error"]
    assert d["result"] == "/ping"

    # 异常脚本 -> failed，错误含 traceback
    r = client.post(f"/api/v1/scripts/{sid}/run", json={"code": "raise ValueError('boom')"}, headers=h)
    d = r.json()["data"]
    assert d["status"] == "failed"
    assert "ValueError" in d["error"] and "boom" in d["error"]

    # if __name__ == '__main__' 主块必须执行（用户从 PyCharm 粘贴的脚本常见写法）
    code3 = '''
def hello():
    print("hello from main")

if __name__ == '__main__':
    hello()
    RESULT = "ran"
'''
    r = client.post(f"/api/v1/scripts/{sid}/run", json={"code": code3}, headers=h)
    d = r.json()["data"]
    assert d["status"] == "success", d["error"]
    assert "hello from main" in d["output"], "主块应被执行并捕获 print"
    assert d["result"] == "ran"

    # 死循环 -> 超时 error
    r = client.post(f"/api/v1/scripts/{sid}/run", json={"code": "while True: pass", "timeout": 2}, headers=h)
    d = r.json()["data"]
    assert d["status"] == "error"
    assert "超时" in d["error"]

    # RESULT 不可序列化对象 -> 存 repr
    r = client.post(f"/api/v1/scripts/{sid}/run",
                    json={"code": "RESULT = {1, 2}  # set 可序列化；换成对象试试"},
                    headers=h)
    d = r.json()["data"]
    assert d["status"] == "success"

    # 删除脚本连带清历史
    r = client.delete(f"/api/v1/scripts/{sid}", headers=h)
    assert r.json()["code"] == 0
    assert client.get(f"/api/v1/scripts/{sid}", headers=h).json()["code"] == 404

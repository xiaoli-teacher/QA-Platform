from .conftest import register_and_login
import json
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from threading import Thread

from app.services.openapi_import import parse_openapi


def blog_document():
    return {
        "openapi": "3.1.0",
        "info": {"title": "Blog fixture", "version": "1"},
        "servers": [{"url": "https://blog.example.invalid/remote-prefix"}],
        "components": {
            "parameters": {
                "Limit": {"in": "query", "name": "limit", "schema": {"default": 20}},
            },
            "securitySchemes": {"apiKey": {"type": "apiKey", "in": "header", "name": "X-Blog-Token"}},
            "requestBodies": {"Post": {
                "required": True,
                "content": {"application/json": {"examples": {"sample": {"value": {"title": "Draft post"}}}}},
            }},
        },
        "paths": {
            "/posts/{post_id}": {
                "parameters": [{"in": "path", "name": "post_id", "required": True}],
                "get": {
                    "summary": "查看文章",
                    "parameters": [
                        {"$ref": "#/components/parameters/Limit"},
                        {"in": "header", "name": "X-Blog-Token", "example": "ignored-demo-key"},
                    ],
                    "responses": {"200": {}, "206": {}, "404": {}},
                },
            },
            "/posts": {
                "post": {"requestBody": {"$ref": "#/components/requestBodies/Post"}, "responses": {"201": {}}},
            },
            "/status": {"get": {"responses": {"200": {}}}},
            "/unresolved": {"$ref": "https://external.example.invalid/paths.json"},
        },
    }


def test_openapi_substitutes_path_and_copies_supported_examples():
    drafts, notices = parse_openapi(json.dumps(blog_document()))
    get_case, post_case = drafts[:2]
    assert get_case.case.url == "/posts/{{post_id}}"
    assert get_case.variables == ["post_id"]
    assert get_case.case.params == {"limit": "20"}
    assert get_case.case.headers == {}
    assert get_case.case.assertions[0].value == "^(?:200|206)$"
    assert post_case.case.body_type == "json" and json.loads(post_case.case.body) == {"title": "Draft post"}
    assert post_case.case.assertions[0].value == 201
    assert all(not draft.case.enabled for draft in drafts)
    assert len(notices) == 1 and "路径" in notices[0]


def test_import_preview_repeat_and_manual_run(client):
    seen = []

    class Blog(BaseHTTPRequestHandler):
        def do_GET(self):
            seen.append(self.path)
            self.send_response(200)
            self.end_headers()
            self.wfile.write(b"blog fixture")

        def log_message(self, *args):
            pass

    with ThreadingHTTPServer(("127.0.0.1", 0), Blog) as server:
        thread = Thread(target=server.serve_forever, daemon=True)
        thread.start()
        try:
            user = {"username": "oas_user", "password": "test123"}
            assert register_and_login(client, json=user).status_code == 200
            token = client.post("/api/v1/auth/login", json=user).json()["data"]["access_token"]
            headers = {"Authorization": f"Bearer {token}"}
            project = client.post("/api/v1/projects", headers=headers, json={
                "name": "Blog", "base_url": f"http://127.0.0.1:{server.server_port}/blog",
            }).json()["data"]
            base = f"/api/v1/projects/{project['id']}"
            existing = client.post(f"{base}/cases", headers=headers,
                                   json={"name": "现有探活用例", "url": "/status"}).json()["data"]
            document = json.dumps(blog_document())
            endpoint = f"{base}/case-imports/openapi"
            preview = client.post(f"{endpoint}/preview", headers=headers, json={"document": document})
            assert preview.status_code == 200
            rows = preview.json()["data"]["operations"]
            assert {row["key"]: row["exists"] for row in rows} == {
                "GET /posts/{}": False, "POST /posts": False, "GET /status": True,
            }
            assert len(client.get(f"{base}/cases", headers=headers).json()["data"]) == 1

            data = {"document": document, "selected": ["GET /posts/{}", "GET /status"]}
            assert client.post(endpoint, headers=headers, json={**data, "selected": ["GET /missing"]}).status_code == 422
            response = client.post(endpoint, headers=headers, json=data)
            assert response.json()["data"] == {"created": 1, "skipped_existing": 1}
            response = client.post(endpoint, headers=headers, json=data)
            assert response.json()["data"] == {"created": 0, "skipped_existing": 2}
            cases = client.get(f"{base}/cases", headers=headers).json()["data"]
            current = next(case for case in cases if case["id"] == existing["id"])
            assert current["name"] == existing["name"] and current["enabled"]
            case = next(case for case in cases if case["id"] != existing["id"])
            assert not case["enabled"]
            assert seen == []

            client.post("/api/v1/env-vars", headers=headers, json={
                "project_id": project["id"], "name": "post_id", "value": "42",
            })
            client.put(f"/api/v1/cases/{case['id']}", headers=headers, json={"enabled": True})
            result = client.post(f"/api/v1/cases/{case['id']}/run", headers=headers).json()["data"]
            assert result["status"] == "success"
            assert seen == ["/blog/posts/42?limit=20"]
        finally:
            server.shutdown()
            thread.join()

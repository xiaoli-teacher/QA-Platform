import json

from .test_data_driven import context, dataset


def test_datasets_preserve_templates_precision_and_revision_conflicts(client, context):
    headers, base = context
    endpoint = f"{base}/case-datasets"
    source = dataset()
    source["rows"][0]["variables"]["count"] = 9007199254740993
    payload = {**source, "rows": json.dumps(source["rows"]), "name": "数量边界"}
    assert client.post(endpoint, json=payload).status_code == 401
    response = client.post(endpoint, headers=headers, json=payload)
    assert response.status_code == 200, response.text
    saved = response.json()["data"]
    assert saved["template"]["body"] == source["template"]["body"]
    assert json.loads(saved["rows"])[0]["variables"]["count"] == 9007199254740993
    assert saved["revision"] == 1
    assert client.get(endpoint, headers=headers).json()["data"][0]["row_count"] == 2
    assert client.post(endpoint, headers=headers, json=payload).status_code == 409

    uri = f"{endpoint}/{saved['id']}"
    updated = client.put(uri, headers=headers, json={**payload, "revision": 1, "name": "数量边界第二版"})
    assert updated.status_code == 200 and updated.json()["data"]["revision"] == 2
    assert client.put(uri, headers=headers, json={**payload, "revision": 1}).status_code == 409
    assert client.delete(uri, headers=headers, params={"revision": 1}).status_code == 409
    loaded = client.get(uri, headers=headers).json()["data"]
    preview = client.post(f"{base}/case-imports/data-driven/preview", headers=headers,
                          json={"template": loaded["template"], "rows": loaded["rows"]})
    assert preview.status_code == 200 and len(preview.json()["data"]["cases"]) == 2
    assert client.delete(uri, headers=headers, params={"revision": 2}).status_code == 200
    assert client.get(uri, headers=headers).status_code == 404


def test_dataset_is_project_scoped_and_removed_with_project(client, context):
    headers, base = context
    saved = client.post(f"{base}/case-datasets", headers=headers, json={**dataset(), "name": "可复用场景"}).json()["data"]
    other = client.post("/api/v1/projects", headers=headers, json={"name": "Other dataset project"}).json()["data"]
    uri = f"/api/v1/projects/{other['id']}/case-datasets/{saved['id']}"
    assert client.get(uri, headers=headers).status_code == 404
    assert client.delete(uri, headers=headers, params={"revision": 1}).status_code == 404
    assert client.delete(base, headers=headers).status_code == 200
    assert client.get(f"{base}/case-datasets/{saved['id']}", headers=headers).status_code == 404

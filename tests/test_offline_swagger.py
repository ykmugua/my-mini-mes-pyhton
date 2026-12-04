"""FastAPI docs 必须离线可用，不依赖外网 CDN。"""

from __future__ import annotations


def test_docs_uses_local_swagger_assets(client):
    response = client.get("/docs")
    assert response.status_code == 200
    body = response.text
    assert "/static/swagger/swagger-ui-bundle.js" in body
    assert "/static/swagger/swagger-ui.css" in body
    assert "/static/swagger/favicon.png" in body
    assert "cdn.jsdelivr.net" not in body
    assert "fastapi.tiangolo.com" not in body
    for asset in (
        "/static/swagger/swagger-ui-bundle.js",
        "/static/swagger/swagger-ui.css",
        "/static/swagger/favicon.png",
    ):
        assert client.get(asset).status_code == 200

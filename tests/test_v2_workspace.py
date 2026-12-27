"""Regression coverage for the isolated Version 2 workspace."""
from fastapi.testclient import TestClient
from backend import v2

client = TestClient(v2.app)


def test_landing_login_and_oauth_return():
    assert "Protect pipelines" in client.get("/").text
    assert "Continue with Google" in client.get("/login").text
    assert "Continue with Google" in client.get("/?auth=ok").text
    assert 'location.replace("/dashboard")' in client.get("/v2-login.js").text
    assert client.get("/v2-oil-terminal.webp").headers["content-type"] == "image/webp"


def test_workspace_pages_and_safe_assets():
    for url in ("/dashboard", "/maps", "/notifications", "/assistant"):
        page = client.get(url)
        assert page.status_code == 200
        assert 'href="/dashboard"' in page.text
        assert '/v2-workspace.js' in page.text
        assert "script-src 'self'" in page.headers["content-security-policy"]
        assert "frame-ancestors 'none'" in page.headers["content-security-policy"]
        assert page.headers["x-frame-options"] == "DENY"
    for asset in ("/v2-home.css", "/v2-home.js", "/v2-workspace.css", "/v2-workspace.js", "/v2-dashboard.js", "/v2-dashboard.css"):
        assert client.get(asset).status_code == 200
    js = client.get("/v2-workspace.js").text
    assert "consent:true" in js
    assert "textContent=content" in js
    assert "credentials:\"same-origin\"" in js

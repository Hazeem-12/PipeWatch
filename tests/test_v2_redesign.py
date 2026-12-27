"""Regression tests for the V2 public design and new secure account routes."""
from contextlib import contextmanager
from unittest.mock import patch
from uuid import uuid4

from fastapi.testclient import TestClient
from fastapi import HTTPException
from backend import v2, v2_password_reset as reset


client = TestClient(v2.app)


def test_approved_pages_and_assets():
    home = client.get("/").text
    assert "Protect pipelines" in home
    assert "Pipeline integrity" in home
    assert home.count('src="/v2-workspace-preview.webp"') == 1
    footer = home.split("<footer", 1)[1]
    assert "How it works" not in footer and "Sign in" not in footer
    assert client.get("/v2-workspace-preview.webp").headers["content-type"] == "image/webp"
    login = client.get("/login?register=1").text
    assert "Confirm password" in login and "Workspace name" in login
    assert 'data-password="password"' in login and "Forgot password?" in login
    for path in ("/dashboard", "/monitoring", "/incidents", "/settings", "/maps", "/assistant", "/notifications"):
        response = client.get(path)
        assert response.status_code == 200
        for nav in ("dashboard", "maps", "monitoring", "incidents", "notifications", "assistant", "settings"):
            assert 'href="/' + nav + '"' in response.text
        assert "frame-ancestors 'none'" in response.headers["content-security-policy"]
    assert client.get("/v2-settings.js").status_code == 200


def test_reset_token_expiry_signature_and_single_use():
    uid = uuid4()
    token = reset.issue(uid, "old-password-hash", "test-only-reset-secret", now=1000)
    assert reset.parse(token, now=1001) == uid
    assert reset.valid(token, "old-password-hash", "test-only-reset-secret", now=1002)
    assert not reset.valid(token, "new-password-hash", "test-only-reset-secret", now=1002)
    assert not reset.valid(token, "old-password-hash", "other-secret", now=1002)
    assert not reset.valid(token[:-1] + ("a" if token[-1] != "a" else "b"), "old-password-hash", "test-only-reset-secret", now=1002)
    assert not reset.valid(token, "old-password-hash", "test-only-reset-secret", now=1901)
    assert reset.parse("bad-token") is None


def test_reset_disabled_until_configured():
    v2.AUTH_ATTEMPTS.clear()
    with patch.object(reset, "config", return_value=None):
        assert not client.get("/api/v2/auth/config").json()["password_reset_enabled"]
        r = client.post("/api/v2/auth/password-reset/request", json={"email": "user@example.test"})
        assert r.status_code == 503
        assert "not configured" in r.json()["detail"]


class Result:
    def __init__(self, row=None): self.row = row
    def fetchone(self): return self.row


def test_reset_revokes_sessions_and_replay_fails():
    uid = uuid4()
    cfg = (("fake-key", "sender@example.test", "https://example.test"), "test-secret")
    old_hash = v2.hash_password("old-password")
    token = reset.issue(uid, old_hash, cfg[1])
    class Conn:
        password = old_hash
        revoked = False
        def execute(self, sql, params=()):
            if "SELECT password_hash" in sql:
                assert params == (uid,)
                return Result({"password_hash": self.password})
            if "UPDATE pipewatch.users" in sql:
                assert params[1] == uid
                self.password = params[0]
            if "DELETE FROM pipewatch.sessions" in sql:
                assert params == (uid,)
                self.revoked = True
            return Result()
    conn = Conn()
    @contextmanager
    def connection(): yield conn
    v2.AUTH_ATTEMPTS.clear()
    with patch.object(reset, "config", return_value=cfg), patch.object(v2, "connection", connection):
        r = client.post("/api/v2/auth/password-reset/confirm", json={"token": token, "password": "new-test-password"})
        assert r.status_code == 200
        assert conn.revoked and v2.verify_password("new-test-password", conn.password)
        assert client.post("/api/v2/auth/password-reset/confirm", json={"token": token, "password": "second-test-password"}).status_code == 400


def test_new_settings_routes_require_membership():
    class Conn: pass
    @contextmanager
    def connection(): yield Conn()
    with patch.object(v2, "connection", connection), patch.object(v2, "signed_in", side_effect=HTTPException(401, "Please sign in.")):
        assert client.get("/api/v2/account/settings").status_code == 401
        assert client.patch("/api/v2/account/profile", json={"name":"New name"}).status_code == 401
        assert client.patch("/api/v2/organizations/" + str(uuid4()), json={"name":"New name"}).status_code == 401
    with patch.object(v2, "connection", connection), patch.object(v2, "signed_in", return_value={"id":uuid4()}), patch.object(v2, "org_membership", side_effect=HTTPException(403, "Not permitted.")):
        assert client.patch("/api/v2/organizations/" + str(uuid4()), json={"name":"New name"}).status_code == 403

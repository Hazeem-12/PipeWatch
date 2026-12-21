"""Google OIDC authorization-code flow. Tokens stay on the server."""
from __future__ import annotations

import base64
import hashlib
import hmac
import json
import os
import secrets
import time
from urllib.parse import urlencode, urlsplit

import httpx
import jwt

AUTH_URL = "https://accounts.google.com/o/oauth2/v2/auth"
TOKEN_URL = "https://oauth2.googleapis.com/token"
KEYS_URL = "https://www.googleapis.com/oauth2/v3/certs"
ISSUERS = ("https://accounts.google.com", "accounts.google.com")
MAX_AGE = 600


class OAuthError(Exception):
    """A safe login failure; provider response must not be exposed."""


def config():
    client_id = os.getenv("GOOGLE_CLIENT_ID", "").strip()
    secret = os.getenv("GOOGLE_CLIENT_SECRET", "").strip()
    origin = os.getenv("PIPEWATCH_V2_APP_ORIGIN", "").rstrip("/")
    parsed = urlsplit(origin)
    local = parsed.hostname in ("localhost", "127.0.0.1", "::1")
    if not client_id or not secret or not parsed.hostname or (
        parsed.scheme != "https" and not (local and parsed.scheme == "http")
    ) or parsed.path or parsed.query or parsed.fragment or parsed.username:
        return None
    return client_id, secret, origin + "/api/v2/auth/google/callback"


def b64(data: bytes) -> str:
    return base64.urlsafe_b64encode(data).decode().rstrip("=")


def unb64(data: str) -> bytes:
    return base64.urlsafe_b64decode(data + "=" * (-len(data) % 4))


def signature(payload: str, secret: str) -> str:
    return b64(hmac.digest(secret.encode(), ("pipewatch-v2-oauth:" + payload).encode(), "sha256"))


def begin(cfg):
    client_id, secret, redirect_uri = cfg
    context = {"state": secrets.token_urlsafe(32), "nonce": secrets.token_urlsafe(32),
               "verifier": secrets.token_urlsafe(48), "created": int(time.time())}
    payload = b64(json.dumps(context, separators=(",", ":")).encode())
    cookie = payload + "." + signature(payload, secret)
    url = AUTH_URL + "?" + urlencode({
        "client_id": client_id, "redirect_uri": redirect_uri, "response_type": "code",
        "scope": "openid email profile", "state": context["state"], "nonce": context["nonce"],
        "code_challenge": b64(hashlib.sha256(context["verifier"].encode()).digest()),
        "code_challenge_method": "S256", "prompt": "select_account",
    })
    return url, cookie


def validate_context(cookie, state, secret, now=None):
    try:
        if not cookie or not state or len(cookie) > 3000 or len(state) > 200:
            raise ValueError
        payload, mac = cookie.split(".", 1)
        if not hmac.compare_digest(mac, signature(payload, secret)):
            raise ValueError
        ctx = json.loads(unb64(payload))
        age = (time.time() if now is None else now) - ctx["created"]
        if not -5 <= age <= MAX_AGE or not hmac.compare_digest(state, ctx["state"]):
            raise ValueError
        if not all(isinstance(ctx[k], str) and 30 <= len(ctx[k]) <= 150 for k in ("nonce", "verifier")):
            raise ValueError
        return ctx
    except (ValueError, KeyError, TypeError, UnicodeError, OverflowError):
        raise OAuthError("Invalid login attempt") from None


def verify_id_token(token, keys, client_id, nonce):
    try:
        if not isinstance(token, str) or len(token) > 20000:
            raise ValueError
        header = jwt.get_unverified_header(token)
        if header.get("alg") != "RS256" or not isinstance(header.get("kid"), str):
            raise ValueError
        candidates = [k for k in keys["keys"] if k.get("kid") == header["kid"]
                      and k.get("kty") == "RSA" and k.get("use", "sig") == "sig"]
        if len(candidates) != 1:
            raise ValueError
        key = jwt.PyJWK.from_dict(candidates[0], algorithm="RS256").key
        claims = jwt.decode(token, key, algorithms=["RS256"], audience=client_id,
                            issuer=ISSUERS, leeway=10,
                            options={"require": ["exp", "iat", "iss", "aud", "sub", "nonce"]})
        if claims.get("nonce") != nonce or claims.get("email_verified") is not True:
            raise ValueError
        if claims.get("azp", client_id) != client_id:
            raise ValueError
        if not isinstance(claims["sub"], str) or not 1 <= len(claims["sub"]) <= 255:
            raise ValueError
        if not isinstance(claims.get("email"), str):
            raise ValueError
        return claims
    except (jwt.PyJWTError, ValueError, TypeError, KeyError, AttributeError):
        raise OAuthError("Invalid Google identity") from None


def exchange(cfg, code, ctx):
    client_id, secret, redirect_uri = cfg
    if not code or len(code) > 4096:
        raise OAuthError("Invalid Google response")
    try:
        with httpx.Client(timeout=12, follow_redirects=False) as client:
            response = client.post(TOKEN_URL, data={
                "code": code, "client_id": client_id, "client_secret": secret,
                "redirect_uri": redirect_uri, "grant_type": "authorization_code",
                "code_verifier": ctx["verifier"],
            })
            response.raise_for_status()
            token = response.json()["id_token"]
            keys = client.get(KEYS_URL)
            keys.raise_for_status()
            return verify_id_token(token, keys.json(), client_id, ctx["nonce"])
    except (httpx.HTTPError, KeyError, ValueError, TypeError):
        raise OAuthError("Google sign in unavailable") from None

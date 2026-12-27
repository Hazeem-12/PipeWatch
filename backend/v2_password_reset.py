"""Optional password recovery. Tokens are bound to the current password hash.

No token database is required: changing the hash invalidates every previous
token. A separate secret and an explicit email provider configuration are
required. This module never logs a reset URL or provider credentials.
"""
from __future__ import annotations

import hashlib
import hmac
import os
import re
import secrets
import threading
import time
from collections import deque
from urllib.parse import urlencode
from uuid import UUID

import httpx

from . import v2_email

TTL = 15 * 60
_WINDOW = 3600
_DAILY = 86400
_LOCK = threading.Lock()
_SENT: deque[tuple[float, str]] = deque()
_TOKEN = re.compile(r"^([0-9a-f]{32})\.([0-9]{1,12})\.([A-Za-z0-9_-]{24})\.([0-9a-f]{64})$")


def config():
    mail = v2_email.config()
    secret = os.environ.get("PIPEWATCH_PASSWORD_RESET_SECRET", "").strip()
    if mail is None or len(secret) < 32:
        return None
    return mail, secret


def issue(user_id: UUID, password_hash: str, secret: str, now: int | None = None) -> str:
    expiration = (int(time.time()) if now is None else now) + TTL
    body = f"{user_id.hex}.{expiration}.{secrets.token_urlsafe(18)}"
    signature = hmac.new(secret.encode(), (body + ":" + password_hash).encode(), hashlib.sha256).hexdigest()
    return body + "." + signature


def parse(token: str, now: int | None = None):
    match = _TOKEN.fullmatch(token)
    if not match:
        return None
    expiration = int(match.group(2))
    current = int(time.time()) if now is None else now
    if expiration < current or expiration > current + TTL:
        return None
    return UUID(hex=match.group(1))


def valid(token: str, password_hash: str | None, secret: str, now: int | None = None) -> bool:
    if not password_hash or parse(token, now) is None:
        return False
    body, signature = token.rsplit(".", 1)
    expected = hmac.new(secret.encode(), (body + ":" + password_hash).encode(), hashlib.sha256).hexdigest()
    return hmac.compare_digest(signature, expected)


def allow_email(email: str) -> bool:
    now = time.monotonic()
    digest = hashlib.sha256(email.encode()).hexdigest()
    with _LOCK:
        while _SENT and _SENT[0][0] < now - _DAILY:
            _SENT.popleft()
        if len(_SENT) >= 50 or sum(key == digest and stamp > now - _WINDOW for stamp, key in _SENT) >= 3:
            return False
        _SENT.append((now, digest))
        return True


def send_reset(cfg, email: str, token: str):
    """Best effort; callers return the same response regardless of eligibility."""
    (key, sender, origin), _ = cfg
    link = origin + "/login?" + urlencode({"reset": token})
    try:
        httpx.post(v2_email.ENDPOINT, headers={"api-key": key, "accept": "application/json"},
                   json={"sender": {"name": "PipeWatch", "email": sender}, "to": [{"email": email}],
                         "subject": "Reset your PipeWatch password",
                         "textContent": "A password reset was requested for your PipeWatch account. "
                         "Use this link within 15 minutes:\n\n" + link + "\n\n"
                         "If you did not request this, ignore this email."},
                   timeout=8, follow_redirects=False)
    except Exception:
        # Deliberately avoid sensitive provider response/logging.
        pass

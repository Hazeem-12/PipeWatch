"""PipeWatch 2.0 PostgreSQL connection. No fallback to the legacy SQLite database."""
from __future__ import annotations

import os
import logging
import ssl
from contextlib import contextmanager
from urllib.parse import urlsplit

import psycopg
from psycopg.rows import dict_row

def database_url() -> str:
    url = os.environ.get("DATABASE_URL", "").strip()
    if not url:
        raise RuntimeError("DATABASE_URL must point to the separate PipeWatch 2.0 database")
    parsed = urlsplit(url)
    if parsed.scheme not in ("postgresql", "postgres") or not parsed.hostname:
        raise RuntimeError("DATABASE_URL must be a PostgreSQL URI")
    # Local test connections are allowed only when explicitly configured.
    local = parsed.hostname in ("localhost", "127.0.0.1", "::1")
    if not local and parsed.path != "/pipewatch2":
        raise RuntimeError("Expected the isolated pipewatch2 database")
    return url

@contextmanager
def connection():
    """Bound each request to one transaction; pooled Neon endpoint is recommended."""
    url = database_url()
    local = urlsplit(url).hostname in ("localhost", "127.0.0.1", "::1")
    kwargs = {} if local else {"sslmode": "verify-full", "sslrootcert": ssl.get_default_verify_paths().cafile or "/etc/ssl/certs/ca-certificates.crt"}
    try:
        with psycopg.connect(url, row_factory=dict_row, connect_timeout=15,
                             prepare_threshold=None, **kwargs) as conn:
            yield conn
    except psycopg.Error as exc:
        # Classify diagnostics without logging the URI, password or SQL payload.
        msg = str(exc).lower()
        categories = {
            "certificate": ("certificate", "sslrootcert", "ssl error", "sslmode"),
            "authentication": ("password authentication", "authentication failed", "role", "sasl", "scram", "channel binding"),
            "dns": ("translate host", "name resolution", "name or service not known"),
            "network": ("timeout", "timed out", "network is unreachable", "connection refused"),
            "permission": ("permission denied", "insufficient privilege"),
            "database": ("database does not exist", "relation", "schema"),
        }
        reason = next((name for name, words in categories.items() if any(word in msg for word in words)), "other")
        logging.getLogger("uvicorn.error").warning("PipeWatch v2 database diagnostic: %s / %s / SQLSTATE %s",
                                                  type(exc).__name__, reason, exc.sqlstate or "none")
        raise

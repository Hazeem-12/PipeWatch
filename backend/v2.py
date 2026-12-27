"""PipeWatch 2.0 API foundation. Separate from the original application.

All organizations are private; scope checks happen inside server transactions.
No actual petroleum equipment is connected.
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
from datetime import datetime, timedelta, timezone
from uuid import UUID

import psycopg
from fastapi import BackgroundTasks, FastAPI, HTTPException, Request, Response, status
from fastapi.responses import JSONResponse, RedirectResponse, FileResponse
from fastapi.exceptions import RequestValidationError
from pydantic import BaseModel, Field, field_validator

from .v2_db import connection
from . import v2_google, v2_password_reset
from pathlib import Path

app = FastAPI(title="PipeWatch 2.0 API", version="2.0.0-dev")
SESSION_SECONDS = 24 * 60 * 60
PUBLIC = os.environ.get("PIPEWATCH_V2_PUBLIC", "1").lower() not in ("0", "false", "no")
COOKIE = "__Host-pipewatch2_session" if PUBLIC else "pipewatch2_session"
AUTH_LOCK = threading.Lock()
AUTH_ATTEMPTS: deque[tuple[float, str]] = deque()
AUTH_WINDOW = 60
AUTH_PER_CLIENT = 12
AUTH_GLOBAL = 100
ROLES = ("admin", "engineer", "operator", "viewer")
EMAIL_RE = re.compile(r"^[^\s@]+@[^\s@]+\.[^\s@]+$")

class Register(BaseModel):
    name: str = Field(min_length=2, max_length=100)
    email: str = Field(min_length=3, max_length=320)
    password: str = Field(min_length=10, max_length=128)
    organization: str = Field(min_length=2, max_length=100)

    @field_validator("name", "organization")
    @classmethod
    def normalized_text(cls, value: str):
        value = value.strip()
        if len(value) < 2:
            raise ValueError("Enter a valid name")
        return value

    @field_validator("email")
    @classmethod
    def email_valid(cls, value: str):
        value = value.strip().lower()
        if not EMAIL_RE.fullmatch(value) or len(value) > 320:
            raise ValueError("Invalid email")
        return value

class Login(BaseModel):
    email: str = Field(min_length=3, max_length=320)
    password: str = Field(min_length=1, max_length=128)

class OrganizationCreate(BaseModel):
    name: str = Field(min_length=2, max_length=100)

    @field_validator("name")
    @classmethod
    def normalized_name(cls, value: str):
        value = value.strip()
        if len(value) < 2:
            raise ValueError("Enter an organization name")
        return value

def hash_password(password: str, salt: str | None = None) -> str:
    salt = salt or secrets.token_hex(16)
    digest = hashlib.pbkdf2_hmac("sha256", password.encode(), bytes.fromhex(salt), 600_000)
    return f"{salt}:{digest.hex()}"

def verify_password(password: str, encoded: str | None) -> bool:
    try:
        if not encoded:
            # Perform comparable work for a nonexistent or Google-only account.
            hash_password(password, "0" * 32)
            return False
        return hmac.compare_digest(hash_password(password, encoded.split(":", 1)[0]), encoded)
    except (ValueError, TypeError):
        return False

def token_hash(token: str) -> str:
    return hashlib.sha256(token.encode()).hexdigest()

def rate_limit(request: Request):
    client = request.client.host if request.client else "unknown"
    now = time.monotonic()
    with AUTH_LOCK:
        while AUTH_ATTEMPTS and now - AUTH_ATTEMPTS[0][0] >= AUTH_WINDOW:
            AUTH_ATTEMPTS.popleft()
        if len(AUTH_ATTEMPTS) >= AUTH_GLOBAL or sum(ip == client for _, ip in AUTH_ATTEMPTS) >= AUTH_PER_CLIENT:
            raise HTTPException(429, "Too many authentication attempts. Please try again later.")
        AUTH_ATTEMPTS.append((now, client))

@app.middleware("http")
async def protect(request: Request, call_next):
    if request.method in ("POST", "PUT", "PATCH", "DELETE"):
        origin = request.headers.get("origin")
        trusted = os.environ.get("PIPEWATCH_V2_APP_ORIGIN", "").rstrip("/")
        # Fail closed for browser-origin writes until the deployment origin is configured.
        if origin and (not trusted or origin != trusted):
            return JSONResponse(status_code=403, content={"detail": "Untrusted origin"})
    response = await call_next(request)
    response.headers["Cache-Control"] = "no-store"
    response.headers["X-Content-Type-Options"] = "nosniff"
    response.headers["X-Frame-Options"] = "DENY"
    return response

@app.exception_handler(RequestValidationError)
async def validation_error_handler(request: Request, exc: RequestValidationError):
    # Do not reflect input values (in particular passwords) in error responses.
    return JSONResponse(status_code=422, content={"detail":"Check the submitted fields.",
                        "fields":[{"location":list(e["loc"]), "message":e["msg"]}
                                  for e in exc.errors()]})

@app.exception_handler(psycopg.Error)
async def database_error_handler(request: Request, exc: psycopg.Error):
    # Never disclose database connection strings, SQL, or account details.
    return JSONResponse(status_code=503, content={"detail": "Database temporarily unavailable."})

@app.exception_handler(RuntimeError)
async def runtime_error_handler(request: Request, exc: RuntimeError):
    return JSONResponse(status_code=503, content={"detail": "Service not configured."})

def set_session(conn, response: Response, user_id: UUID):
    token = secrets.token_urlsafe(32)
    conn.execute(
        "INSERT INTO pipewatch.sessions(token_hash,user_id,expires_at) VALUES (%s,%s,%s)",
        (token_hash(token), user_id, datetime.now(timezone.utc) + timedelta(seconds=SESSION_SECONDS)),
    )
    response.set_cookie(COOKIE, token, max_age=SESSION_SECONDS, httponly=True,
                        secure=PUBLIC, samesite="strict", path="/")

def signed_in(conn, request: Request):
    token = request.cookies.get(COOKIE, "")
    if not token or len(token) > 100:
        raise HTTPException(401, "Please sign in.")
    user = conn.execute("""
      SELECT u.id,u.display_name,u.email,u.email_verified_at
      FROM pipewatch.sessions s JOIN pipewatch.users u ON u.id=s.user_id
      WHERE s.token_hash=%s AND s.expires_at>now()
    """, (token_hash(token),)).fetchone()
    if user is None:
        raise HTTPException(401, "Please sign in again.")
    return user

def org_membership(conn, org_id: UUID, user_id: UUID, allowed=ROLES):
    member = conn.execute("""
      SELECT o.id,o.name,m.role FROM pipewatch.memberships m
      JOIN pipewatch.organizations o ON o.id=m.org_id
      WHERE m.org_id=%s AND m.user_id=%s
    """, (org_id, user_id)).fetchone()
    if member is None:
        # No cross-workspace existence disclosure.
        raise HTTPException(404, "Organization not found.")
    if member["role"] not in allowed:
        raise HTTPException(403, "You do not have permission for this action.")
    return member

def user_view(conn, user):
    orgs = conn.execute("""
      SELECT o.id,o.name,m.role FROM pipewatch.memberships m
      JOIN pipewatch.organizations o ON o.id=m.org_id
      WHERE m.user_id=%s ORDER BY m.created_at,o.id
    """, (user["id"],)).fetchall()
    return {"id": user["id"], "name": user["display_name"], "email": user["email"],
            "email_verified": user["email_verified_at"] is not None, "organizations": orgs}

def audit(conn, org_id, user_id, action, resource_type, resource_id):
    conn.execute("""
      INSERT INTO pipewatch.audit_logs(org_id,actor_user_id,action,resource_type,resource_id)
      VALUES (%s,%s,%s,%s,%s)
    """, (org_id,user_id,action,resource_type,resource_id))

def create_organization(conn, user_id, name):
    org = conn.execute(
        "INSERT INTO pipewatch.organizations(name) VALUES (%s) RETURNING id,name",
        (name,),
    ).fetchone()
    conn.execute("INSERT INTO pipewatch.memberships(org_id,user_id,role) VALUES (%s,%s,'admin')",
                 (org["id"],user_id))
    conn.execute("INSERT INTO pipewatch.notification_preferences(org_id,user_id) VALUES (%s,%s)",
                 (org["id"],user_id))
    audit(conn, org["id"], user_id, "organization.created", "organization", org["id"])
    return {**org, "role":"admin"}

@app.get("/api/v2/health")
def health():
    with connection() as conn:
        result = conn.execute("""
          SELECT current_database() AS db, to_regclass('pipewatch.users') IS NOT NULL AS schema_ready,
                 EXISTS (SELECT 1 FROM pg_extension WHERE extname='postgis') AS postgis
        """).fetchone()
    if not result["schema_ready"] or not result["postgis"]:
        raise HTTPException(503, "Database schema not ready.")
    return {"status":"ok","database":"postgresql","schema_ready":True,"postgis":True,"mode":"development"}

@app.post("/api/v2/auth/register", status_code=status.HTTP_201_CREATED)
def register(data: Register, request: Request, response: Response):
    rate_limit(request)
    password = hash_password(data.password)
    try:
        with connection() as conn:
            # Serialize account creation to enforce an inexpensive development quota.
            conn.execute("SELECT pg_advisory_xact_lock(882103821)")
            if conn.execute("SELECT count(*) AS n FROM pipewatch.users").fetchone()["n"] >= 100:
                raise HTTPException(503,"Development account limit reached.")
            user = conn.execute("""
              INSERT INTO pipewatch.users(email,display_name,password_hash)
              VALUES (%s,%s,%s) RETURNING id,display_name,email,email_verified_at
            """, (data.email,data.name,password)).fetchone()
            create_organization(conn, user["id"], data.organization)
            set_session(conn,response,user["id"])
            return user_view(conn,user)
    except psycopg.errors.UniqueViolation:
        raise HTTPException(409,"An account already exists for this email.")

@app.post("/api/v2/auth/login")
def login(data: Login, request: Request, response: Response):
    rate_limit(request)
    with connection() as conn:
        user = conn.execute("""
          SELECT id,display_name,email,email_verified_at,password_hash FROM pipewatch.users
          WHERE lower(email)=%s FOR SHARE
        """, (data.email.strip().lower(),)).fetchone()
        if not verify_password(data.password,user["password_hash"] if user else None):
            raise HTTPException(401,"Incorrect email or password.")
        set_session(conn,response,user["id"])
        return user_view(conn,user)

@app.post("/api/v2/auth/logout")
def logout(request: Request, response: Response):
    token = request.cookies.get(COOKIE,"")
    if token and len(token) <= 100:
        with connection() as conn:
            conn.execute("DELETE FROM pipewatch.sessions WHERE token_hash=%s", (token_hash(token),))
    response.delete_cookie(COOKIE, path="/", secure=PUBLIC, httponly=True, samesite="strict")
    return {"status":"signed_out"}

@app.get("/api/v2/me")
def me(request: Request):
    with connection() as conn:
        return user_view(conn,signed_in(conn,request))


class ProfileUpdate(BaseModel):
    name: str = Field(min_length=2, max_length=100)

    @field_validator("name")
    @classmethod
    def normalized(cls, value: str):
        value = value.strip()
        if len(value) < 2:
            raise ValueError("Enter a valid name")
        return value


class PasswordChange(BaseModel):
    current_password: str = Field(min_length=1, max_length=128)
    password: str = Field(min_length=10, max_length=128)


class ResetRequest(BaseModel):
    email: str = Field(min_length=3, max_length=320)

    @field_validator("email")
    @classmethod
    def normalized(cls, value: str):
        value = value.strip().lower()
        if not EMAIL_RE.fullmatch(value):
            raise ValueError("Invalid email")
        return value


class ResetConfirmation(BaseModel):
    token: str = Field(min_length=1, max_length=256)
    password: str = Field(min_length=10, max_length=128)


@app.get("/api/v2/account/settings")
def account_settings(request: Request):
    with connection() as conn:
        user = signed_in(conn, request)
        detail = conn.execute("SELECT password_hash IS NOT NULL AS has_password FROM pipewatch.users WHERE id=%s",
                              (user["id"],)).fetchone()
        return {**user_view(conn, user), "has_password": bool(detail["has_password"])}


@app.patch("/api/v2/account/profile")
def update_profile(data: ProfileUpdate, request: Request):
    with connection() as conn:
        user = signed_in(conn, request)
        updated = conn.execute("""
          UPDATE pipewatch.users SET display_name=%s WHERE id=%s
          RETURNING id,display_name,email,email_verified_at
        """, (data.name, user["id"])).fetchone()
        return user_view(conn, updated)


@app.post("/api/v2/account/password")
def change_password(data: PasswordChange, request: Request, response: Response):
    rate_limit(request)
    with connection() as conn:
        user = signed_in(conn, request)
        row = conn.execute("SELECT password_hash FROM pipewatch.users WHERE id=%s FOR UPDATE",
                           (user["id"],)).fetchone()
        if not row["password_hash"] or not verify_password(data.current_password, row["password_hash"]):
            raise HTTPException(400, "Current password is incorrect or this account uses Google sign in.")
        conn.execute("UPDATE pipewatch.users SET password_hash=%s WHERE id=%s",
                     (hash_password(data.password), user["id"]))
        conn.execute("DELETE FROM pipewatch.sessions WHERE user_id=%s", (user["id"],))
        set_session(conn, response, user["id"])
        return {"status": "updated"}


@app.post("/api/v2/auth/password-reset/request")
def request_password_reset(data: ResetRequest, request: Request, tasks: BackgroundTasks):
    rate_limit(request)
    cfg = v2_password_reset.config()
    if cfg is None:
        raise HTTPException(503, "Email password recovery is not configured.")
    # Perform the lookup and delivery asynchronously, so eligibility is not
    # disclosed by the response body or network send time.
    if v2_password_reset.allow_email(data.email):
        def deliver():
            try:
                with connection() as conn:
                    row = conn.execute("SELECT id,email,password_hash FROM pipewatch.users WHERE lower(email)=%s",
                                       (data.email,)).fetchone()
                if row and row["password_hash"]:
                    token = v2_password_reset.issue(row["id"], row["password_hash"], cfg[1])
                    v2_password_reset.send_reset(cfg, row["email"], token)
            except Exception:
                pass
        tasks.add_task(deliver)
    return {"status": "accepted"}


@app.post("/api/v2/auth/password-reset/confirm")
def confirm_password_reset(data: ResetConfirmation, request: Request):
    rate_limit(request)
    cfg = v2_password_reset.config()
    if cfg is None:
        raise HTTPException(503, "Email password recovery is not configured.")
    user_id = v2_password_reset.parse(data.token)
    if user_id is None:
        raise HTTPException(400, "Reset link is invalid or expired.")
    with connection() as conn:
        row = conn.execute("SELECT password_hash FROM pipewatch.users WHERE id=%s FOR UPDATE",
                           (user_id,)).fetchone()
        if not row or not v2_password_reset.valid(data.token, row["password_hash"], cfg[1]):
            raise HTTPException(400, "Reset link is invalid or expired.")
        conn.execute("UPDATE pipewatch.users SET password_hash=%s WHERE id=%s",
                     (hash_password(data.password), user_id))
        conn.execute("DELETE FROM pipewatch.sessions WHERE user_id=%s", (user_id,))
        return {"status": "updated"}


@app.get("/api/v2/organizations")
def organizations(request: Request):
    with connection() as conn:
        return user_view(conn,signed_in(conn,request))["organizations"]

@app.post("/api/v2/organizations", status_code=201)
def new_organization(data: OrganizationCreate, request: Request):
    with connection() as conn:
        user = signed_in(conn,request)
        # Serialize workspace creation for this identity and cap prototype resources.
        conn.execute("SELECT id FROM pipewatch.users WHERE id=%s FOR UPDATE", (user["id"],))
        count = conn.execute("SELECT count(*) AS n FROM pipewatch.memberships WHERE user_id=%s AND role='admin'",
                             (user["id"],)).fetchone()["n"]
        if count >= 5:
            raise HTTPException(409,"Development workspace limit reached.")
        return create_organization(conn,user["id"],data.name)

@app.get("/api/v2/organizations/{org_id}")
def organization(org_id: UUID, request: Request):
    with connection() as conn:
        user = signed_in(conn,request)
        return org_membership(conn,org_id,user["id"])


@app.patch("/api/v2/organizations/{org_id}")
def rename_organization(org_id: UUID, data: OrganizationCreate, request: Request):
    with connection() as conn:
        user = signed_in(conn, request)
        member = org_membership(conn, org_id, user["id"], ("admin",))
        conn.execute("UPDATE pipewatch.organizations SET name=%s WHERE id=%s", (data.name, org_id))
        audit(conn, org_id, user["id"], "organization.renamed", "organization", org_id)
        return {**member, "name": data.name}


@app.get("/api/v2/organizations/{org_id}/members")
def members(org_id: UUID, request: Request):
    with connection() as conn:
        user = signed_in(conn,request)
        org_membership(conn,org_id,user["id"],("admin",))
        return conn.execute("""
          SELECT u.id,u.display_name AS name,u.email,m.role
          FROM pipewatch.memberships m JOIN pipewatch.users u ON u.id=m.user_id
          WHERE m.org_id=%s ORDER BY m.created_at,u.id
        """, (org_id,)).fetchall()



# Google OIDC integration, isolated to the development API.
OAUTH_COOKIE = "__Host-pipewatch2_oauth" if PUBLIC else "pipewatch2_oauth"


def google_account(conn, claims):
    """Find by immutable Google subject. Never attach to an existing email account."""
    subject = claims["sub"]
    email = claims["email"].strip().lower()
    if len(email) > 320 or not EMAIL_RE.fullmatch(email):
        raise v2_google.OAuthError("Invalid account email")
    conn.execute("SELECT pg_advisory_xact_lock(882103821)")
    user = conn.execute("""
      SELECT id,display_name,email,email_verified_at FROM pipewatch.users
      WHERE google_subject=%s
    """, (subject,)).fetchone()
    if user:
        return user
    if conn.execute("SELECT id FROM pipewatch.users WHERE lower(email)=%s", (email,)).fetchone():
        # Email is NOT an authentication factor for linking existing accounts.
        raise HTTPException(409, "Use your existing email login. Google account linking is not available yet.")
    if conn.execute("SELECT count(*) AS n FROM pipewatch.users").fetchone()["n"] >= 100:
        raise HTTPException(503, "Development account limit reached.")
    raw_name = claims.get("name")
    name = (raw_name.strip()[:100] if isinstance(raw_name, str) else "") or "PipeWatch user"
    org_name = (name + " workspace")[:100]
    user = conn.execute("""
      INSERT INTO pipewatch.users(email,display_name,google_subject,email_verified_at)
      VALUES (%s,%s,%s,now()) RETURNING id,display_name,email,email_verified_at
    """, (email,name,subject)).fetchone()
    create_organization(conn,user["id"],org_name)
    return user


@app.get("/api/v2/auth/config")
def auth_config():
    return {"google_enabled": v2_google.config() is not None,
            "password_reset_enabled": v2_password_reset.config() is not None}


@app.get("/api/v2/auth/google/start")
def google_start(request: Request):
    cfg = v2_google.config()
    if cfg is None:
        raise HTTPException(503, "Google sign in is not configured.")
    rate_limit(request)
    url, cookie = v2_google.begin(cfg)
    response = RedirectResponse(url, status_code=303, headers={"Referrer-Policy": "no-referrer"})
    response.set_cookie(OAUTH_COOKIE, cookie, max_age=v2_google.MAX_AGE, httponly=True,
                        secure=PUBLIC, samesite="lax", path="/")
    return response


def oauth_return(result="ok"):
    response = RedirectResponse("/?auth=" + result, status_code=303,
                                headers={"Referrer-Policy": "no-referrer"})
    response.delete_cookie(OAUTH_COOKIE, path="/", secure=PUBLIC, httponly=True, samesite="lax")
    return response


@app.get("/api/v2/auth/google/callback")
def google_callback(request: Request, code: str = "", state: str = "", error: str = ""):
    cfg = v2_google.config()
    if cfg is None:
        return oauth_return("unavailable")
    try:
        rate_limit(request)
        ctx = v2_google.validate_context(request.cookies.get(OAUTH_COOKIE), state, cfg[1])
        if error:
            return oauth_return("cancelled")
        claims = v2_google.exchange(cfg, code, ctx)
        response = oauth_return()
        with connection() as conn:
            user = google_account(conn, claims)
            set_session(conn, response, user["id"])
        return response
    except v2_google.OAuthError:
        return oauth_return("failed")
    except HTTPException as exc:
        return oauth_return("existing" if exc.status_code == 409 else "unavailable")
    except psycopg.Error:
        return oauth_return("unavailable")


_LOGIN_DIR = Path(__file__).parent / "v2_web"


@app.get("/", include_in_schema=False)
def staging_login(auth: str = ""):
    return FileResponse(_LOGIN_DIR / ("index.html" if auth else "home.html"), headers={
        "Content-Security-Policy": "default-src 'none'; script-src 'self'; style-src 'self'; img-src 'self'; connect-src 'self'; base-uri 'none'; frame-ancestors 'none'; form-action 'self'",
        "Referrer-Policy": "no-referrer",
    })


@app.get("/v2-login.js", include_in_schema=False)
def staging_login_script():
    return FileResponse(_LOGIN_DIR / "login.js", media_type="application/javascript")


@app.get("/v2-login.css", include_in_schema=False)
def staging_login_style():
    return FileResponse(_LOGIN_DIR / "login.css", media_type="text/css")


from . import v2_maps
app.include_router(v2_maps.build_router(connection, signed_in, org_membership, audit))


@app.get("/maps", include_in_schema=False)
def mapping_page():
    return FileResponse(_LOGIN_DIR / "maps.html", headers={
        "Content-Security-Policy": "default-src 'none'; script-src 'self'; style-src 'self' 'unsafe-inline'; img-src 'self' data: blob: https://tiles.openfreemap.org; connect-src 'self' https://tiles.openfreemap.org; base-uri 'none'; frame-ancestors 'none'; form-action 'self'",
        "Referrer-Policy": "no-referrer",
    })


@app.get("/v2-maps.js", include_in_schema=False)
def mapping_script():
    return FileResponse(_LOGIN_DIR / "maps.js", media_type="application/javascript")


@app.get("/v2-maps.css", include_in_schema=False)
def mapping_style():
    return FileResponse(_LOGIN_DIR / "maps.css", media_type="text/css")


@app.get("/leaflet.js", include_in_schema=False)
def leaflet_script():
    return FileResponse(_LOGIN_DIR / "vendor" / "leaflet.js", media_type="application/javascript")


@app.get("/leaflet.css", include_in_schema=False)
def leaflet_style():
    return FileResponse(_LOGIN_DIR / "vendor" / "leaflet.css", media_type="text/css")


@app.get("/protomaps-leaflet.js", include_in_schema=False)
def protomaps_script():
    return FileResponse(_LOGIN_DIR / "vendor" / "protomaps-leaflet.js", media_type="application/javascript")


from . import v2_simulation
app.include_router(v2_simulation.build_router(connection, signed_in, org_membership, audit))

from . import v2_notifications
app.include_router(v2_notifications.build_router(connection, signed_in, org_membership))


@app.get("/notifications", include_in_schema=False)
def notifications_page():
    return FileResponse(_LOGIN_DIR / "notifications.html", headers={
        "Content-Security-Policy": "default-src 'none'; script-src 'self'; style-src 'self'; img-src 'self'; connect-src 'self'; base-uri 'none'; frame-ancestors 'none'; form-action 'self'",
        "Referrer-Policy": "no-referrer",
    })


@app.get("/v2-notifications.js", include_in_schema=False)
def notifications_script():
    return FileResponse(_LOGIN_DIR / "notifications.js", media_type="application/javascript")


from . import v2_ai
app.include_router(v2_ai.build_router(connection, signed_in, org_membership, audit))


@app.get("/assistant", include_in_schema=False)
def assistant_page():
    return FileResponse(_LOGIN_DIR / "assistant.html",headers={
        "Content-Security-Policy":"default-src 'none'; script-src 'self'; style-src 'self'; img-src 'self'; connect-src 'self'; base-uri 'none'; frame-ancestors 'none'; form-action 'self'",
        "Referrer-Policy":"no-referrer",
    })


@app.get("/v2-assistant.js", include_in_schema=False)
def assistant_script():
    return FileResponse(_LOGIN_DIR / "assistant.js",media_type="application/javascript")


@app.get("/v2-assistant.css", include_in_schema=False)
def assistant_style():
    return FileResponse(_LOGIN_DIR / "assistant.css",media_type="text/css")


_V2_PAGE_HEADERS = {
    "Content-Security-Policy": "default-src 'none'; script-src 'self'; style-src 'self'; img-src 'self'; connect-src 'self'; base-uri 'none'; frame-ancestors 'none'; form-action 'self'",
    "Referrer-Policy": "no-referrer",
}

@app.get("/login", include_in_schema=False)
def login_page():
    return FileResponse(_LOGIN_DIR / "index.html", headers=_V2_PAGE_HEADERS)

@app.get("/dashboard", include_in_schema=False)
@app.get("/monitoring", include_in_schema=False)
@app.get("/incidents", include_in_schema=False)
def dashboard_page():
    return FileResponse(_LOGIN_DIR / "dashboard.html", headers={
        **_V2_PAGE_HEADERS,
        "Content-Security-Policy": "default-src 'none'; script-src 'self'; style-src 'self' 'unsafe-inline'; img-src 'self' data: blob:; connect-src 'self'; base-uri 'none'; frame-ancestors 'none'; form-action 'self'",
    })

@app.get("/settings", include_in_schema=False)
def settings_page():
    return FileResponse(_LOGIN_DIR / "settings.html", headers=_V2_PAGE_HEADERS)


@app.get("/v2-workspace-preview.webp", include_in_schema=False)
def v2_workspace_preview():
    return FileResponse(_LOGIN_DIR / "workspace-preview.webp", media_type="image/webp")


@app.get("/v2-oil-terminal.webp", include_in_schema=False)
def v2_oil_terminal():
    image = _LOGIN_DIR / "oil-terminal.webp"
    if not image.is_file():
        image = Path(__file__).resolve().parent.parent / "frontend" / "public" / "assets" / "oil-terminal.webp"
    return FileResponse(image, media_type="image/webp")

@app.get("/v2-scene/scene.js", include_in_schema=False)
def v2_scene_script():
    scene = _LOGIN_DIR / "scene.js"
    if not scene.is_file():
        scene = Path(__file__).resolve().parent.parent / "frontend" / "dist-v2-scene" / "scene.js"
    if not scene.is_file():
        raise HTTPException(404, "3D bundle not built.")
    return FileResponse(scene, media_type="application/javascript")

def _web_asset(filename, media_type):
    def asset():
        return FileResponse(_LOGIN_DIR / filename, media_type=media_type)
    return asset

for _name in ("home", "workspace", "dashboard", "settings"):
    for _ext, _mime in (("css", "text/css"), ("js", "application/javascript")):
        app.add_api_route(f"/v2-{_name}.{_ext}", _web_asset(f"{_name}.{_ext}", _mime), methods=["GET"], include_in_schema=False)

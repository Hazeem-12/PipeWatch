"""PipeWatch localhost demonstration. No actual petroleum equipment is connected."""
from __future__ import annotations
import asyncio, base64, contextlib, hashlib, hmac, json, math, os, secrets, sqlite3, threading, time
from collections import deque
from datetime import datetime, timezone
from pathlib import Path
from typing import Literal
from fastapi import FastAPI, Request, Response, HTTPException, Depends
from fastapi.responses import FileResponse, JSONResponse
from fastapi.staticfiles import StaticFiles
from pydantic import BaseModel, Field
try:
    from . import gemini
except ImportError:  # Existing standalone backend tests
    import gemini

ROOT = Path(__file__).resolve().parent
DB = Path(os.environ.get("PIPEWATCH_DB", ROOT / "data" / "pipewatch.sqlite3"))
DIST = ROOT.parent / "frontend" / "dist"
INTERVAL = 2
PUBLIC_MODE = os.environ.get("PIPEWATCH_PUBLIC", "").lower() in {"1", "true", "yes"}
COOKIE = "__Host-pipewatch_session" if PUBLIC_MODE else "pipewatch_session"
PUBLIC_ACCOUNT_LIMIT = 50
AUTH_WINDOW_SECONDS = 60
AUTH_PER_CLIENT = 20
AUTH_GLOBAL = 120
AI_DAILY_ORG = 6
AI_DAILY_GLOBAL = 30
AI_CONCURRENCY = threading.BoundedSemaphore(2)
AI_LOCK = threading.Lock()
AI_PENDING: set[int] = set()
_auth_attempts: deque[tuple[float, str]] = deque()
B64 = lambda x: base64.urlsafe_b64encode(x).decode().rstrip("=")

def utc():
    return datetime.now(timezone.utc).isoformat()

@contextlib.contextmanager
def connection():
    DB.parent.mkdir(parents=True, exist_ok=True)
    con = sqlite3.connect(DB, timeout=10)
    con.row_factory = sqlite3.Row
    con.execute("PRAGMA foreign_keys=ON")
    try:
        with con:
            yield con
    finally:
        con.close()

def initialize():
    with connection() as con:
        con.executescript("""
        CREATE TABLE IF NOT EXISTS config (k TEXT PRIMARY KEY, v TEXT NOT NULL);
        CREATE TABLE IF NOT EXISTS organizations (id INTEGER PRIMARY KEY, name TEXT NOT NULL);
        CREATE TABLE IF NOT EXISTS users (id INTEGER PRIMARY KEY, org_id INTEGER NOT NULL REFERENCES organizations(id), name TEXT NOT NULL, email TEXT UNIQUE NOT NULL, password TEXT NOT NULL);
        CREATE TABLE IF NOT EXISTS sessions (id TEXT PRIMARY KEY, user_id INTEGER NOT NULL REFERENCES users(id), expires INTEGER NOT NULL);
        CREATE TABLE IF NOT EXISTS simulations (org_id INTEGER PRIMARY KEY REFERENCES organizations(id), state TEXT NOT NULL);
        CREATE TABLE IF NOT EXISTS incidents (id INTEGER PRIMARY KEY, org_id INTEGER NOT NULL REFERENCES organizations(id), section INTEGER NOT NULL, created_at TEXT NOT NULL, resolved_at TEXT, loss_pct REAL NOT NULL, pressure_drop REAL NOT NULL, lost_m3 REAL NOT NULL DEFAULT 0);
        CREATE TABLE IF NOT EXISTS incident_analyses (incident_id INTEGER PRIMARY KEY REFERENCES incidents(id), model TEXT NOT NULL, generated_at TEXT NOT NULL, report TEXT NOT NULL);
        CREATE TABLE IF NOT EXISTS ai_attempts (org_id INTEGER NOT NULL REFERENCES organizations(id), attempted_at REAL NOT NULL);
        CREATE INDEX IF NOT EXISTS ai_attempts_time ON ai_attempts(attempted_at);
        """)
        con.execute("INSERT OR IGNORE INTO config VALUES ('jwt_secret', ?)", (secrets.token_hex(48),))
        con.execute("DELETE FROM sessions WHERE expires < ?", (int(time.time()),))

def pw_hash(password, salt=None):
    salt = salt or secrets.token_hex(16)
    digest = hashlib.pbkdf2_hmac("sha256", password.encode(), bytes.fromhex(salt), 600_000)
    return salt + ":" + digest.hex()

def valid_password(password, encoded):
    return hmac.compare_digest(pw_hash(password, encoded.split(":")[0]), encoded)

def sign(con, payload):
    key = con.execute("SELECT v FROM config WHERE k='jwt_secret'").fetchone()[0].encode()
    header = B64(b'{"alg":"HS256","typ":"JWT"}')
    data = B64(json.dumps(payload, separators=(",", ":")).encode())
    body = header + "." + data
    return body + "." + B64(hmac.new(key, body.encode(), hashlib.sha256).digest())

def set_session(con, response, user_id):
    sid, expiry = secrets.token_urlsafe(24), int(time.time()) + 86400
    con.execute("INSERT INTO sessions VALUES (?, ?, ?)", (sid, user_id, expiry))
    token = sign(con, {"sub": user_id, "jti": sid, "exp": expiry})
    response.set_cookie(COOKIE, token, httponly=True, samesite="strict", secure=PUBLIC_MODE, max_age=86400, path="/")

def session_claims(request, con):
    try:
        token = request.cookies.get(COOKIE, "")
        _, encoded, _ = token.split(".")
        payload = json.loads(base64.urlsafe_b64decode(encoded + "=" * (-len(encoded) % 4)))
        if not hmac.compare_digest(token, sign(con, payload)) or payload["exp"] < time.time():
            raise ValueError()
        row = con.execute("SELECT user_id FROM sessions WHERE id=? AND expires>?", (payload["jti"], time.time())).fetchone()
        if not row or row[0] != payload["sub"]:
            raise ValueError()
        return payload
    except (ValueError, KeyError, TypeError, json.JSONDecodeError):
        raise HTTPException(401, "Please sign in again.")

def current_user(request: Request):
    with connection() as con:
        claims = session_claims(request, con)
        row = con.execute("SELECT u.id,u.name,u.email,u.org_id,o.name organization FROM users u JOIN organizations o ON o.id=u.org_id WHERE u.id=?", (claims["sub"],)).fetchone()
        if not row:
            raise HTTPException(401, "Account not found.")
        return dict(row)

def base_state():
    return {"tick": 0, "fault": None, "streak": 0, "event_id": None, "history": [], "readings": [], "sections": [], "lost_m3": 0, "last_update": utc()}

def sample(state, con=None, org_id=None):
    state["tick"] += 1
    t, fault = state["tick"], state["fault"]
    inlet = 120 + 1.2 * math.sin(t / 7)
    readings = []
    for i in range(5):
        downstream = fault is not None and i >= fault
        normal = round(10.5 - 0.3*i + .055*math.sin(t/5+i), 3)
        pressure = round(normal - (1.25 if downstream else 0), 3)
        flow = round(inlet * (.88 if downstream else 1), 2)
        readings.append({"station": i+1, "flow": flow, "pressure": pressure, "expected_pressure": round(10.5-.3*i, 2), "temperature": round(38.1+.26*math.sin(t/11+i*.3), 1)})
    sections = []
    for i in range(4):
        a, b = readings[i], readings[i+1]
        pct = max(0, (a["flow"] - b["flow"]) / a["flow"] * 100)
        deficit = max(0, b["expected_pressure"] - b["pressure"])
        abnormal = pct > 5 and deficit > .5
        if i+1 == fault:
            state["streak"] = state["streak"] + 1 if abnormal else 0
            state["lost_m3"] += max(0, a["flow"]-b["flow"]) * INTERVAL / 3600
            if state["streak"] >= 3 and state["event_id"] is None and con is not None:
                cur = con.execute("INSERT INTO incidents (org_id,section,created_at,loss_pct,pressure_drop,lost_m3) VALUES (?,?,?,?,?,?)", (org_id,i+1,utc(),pct,deficit,state["lost_m3"]))
                state["event_id"] = cur.lastrowid
            if state["event_id"] and con is not None:
                con.execute("UPDATE incidents SET lost_m3=? WHERE id=? AND org_id=?", (state["lost_m3"],state["event_id"],org_id))
        status = "confirmed" if abnormal and i+1 == fault and state["streak"] >= 3 else "suspected" if abnormal else "normal"
        sections.append({"section": i+1, "flow_loss_pct": round(pct,2), "pressure_deficit": round(deficit,2), "status": status, "streak": state["streak"] if i+1 == fault else 0})
    state["readings"], state["sections"], state["last_update"] = readings, sections, utc()
    state["history"] = (state["history"] + [{"time": state["last_update"], "inlet": readings[0]["flow"], "outlet": readings[-1]["flow"], "inlet_pressure": readings[0]["pressure"], "outlet_pressure": readings[-1]["pressure"]}])[-60:]
    return state

def save_state(con, org, state):
    con.execute("INSERT INTO simulations VALUES (?,?) ON CONFLICT(org_id) DO UPDATE SET state=excluded.state", (org,json.dumps(state)))

def load_state(con, org):
    row = con.execute("SELECT state FROM simulations WHERE org_id=?", (org,)).fetchone()
    return json.loads(row[0]) if row else sample(base_state())

async def simulation_loop():
    while True:
        await asyncio.sleep(INTERVAL)
        try:
            with connection() as con:
                con.execute("BEGIN IMMEDIATE")
                for row in con.execute("SELECT * FROM simulations").fetchall():
                    save_state(con, row["org_id"], sample(json.loads(row["state"]), con, row["org_id"]))
        except Exception as exc:
            print("Simulation tick failed:", exc)

@contextlib.asynccontextmanager
async def lifespan(app):
    initialize()
    task = asyncio.create_task(simulation_loop())
    yield
    task.cancel()
    with contextlib.suppress(asyncio.CancelledError):
        await task

app = FastAPI(
    title="PipeWatch Simulation API",
    lifespan=lifespan,
    docs_url=None if PUBLIC_MODE else "/docs",
    redoc_url=None if PUBLIC_MODE else "/redoc",
    openapi_url=None if PUBLIC_MODE else "/openapi.json",
)

@app.middleware("http")
async def public_demo_protection(request: Request, call_next):
    if not PUBLIC_MODE:
        return await call_next(request)
    if request.method not in {"GET", "HEAD", "OPTIONS"} and request.url.path.startswith("/api/"):
        origin = request.headers.get("origin")
        expected = "https://" + request.headers.get("host", "").lower()
        if (origin and origin.lower() != expected) or request.headers.get("sec-fetch-site") == "cross-site":
            return JSONResponse({"detail":"Cross-origin requests are not permitted."}, status_code=403)
        length = request.headers.get("content-length")
        if length and (not length.isdecimal() or int(length) > 32768):
            return JSONResponse({"detail":"Request body is too large."}, status_code=413)
    if request.method == "POST" and request.url.path in {"/api/login", "/api/register"}:
        now = time.monotonic()
        while _auth_attempts and _auth_attempts[0][0] <= now - AUTH_WINDOW_SECONDS:
            _auth_attempts.popleft()
        client = request.client.host if request.client else "unknown"
        if len(_auth_attempts) >= AUTH_GLOBAL or sum(ip == client for _, ip in _auth_attempts) >= AUTH_PER_CLIENT:
            return JSONResponse({"detail":"Too many authentication attempts. Please wait a minute."}, status_code=429, headers={"Retry-After":"60"})
        _auth_attempts.append((now, client))
    response = await call_next(request)
    response.headers["X-Content-Type-Options"] = "nosniff"
    response.headers["X-Frame-Options"] = "DENY"
    response.headers["Referrer-Policy"] = "strict-origin-when-cross-origin"
    response.headers["Content-Security-Policy"] = "default-src 'self'; script-src 'self'; style-src 'self' 'unsafe-inline'; img-src 'self' data: blob:; connect-src 'self'; font-src 'self'; object-src 'none'; frame-ancestors 'none'; base-uri 'self'; form-action 'self'"
    if request.url.path.startswith("/api/"):
        response.headers["Cache-Control"] = "no-store"
    return response

class Register(BaseModel):
    organization: str = Field(min_length=2,max_length=100)
    name: str = Field(min_length=2,max_length=100)
    email: str = Field(min_length=3,max_length=160)
    password: str = Field(min_length=8,max_length=128)

class Login(BaseModel):
    email: str = Field(max_length=160)
    password: str = Field(max_length=128)

class Fault(BaseModel):
    section: Literal[1,2,3,4] | None = None

@app.get("/api/health")
def health():
    if PUBLIC_MODE and not (DIST / "index.html").is_file():
        raise HTTPException(503, "Frontend unavailable.")
    with connection() as con:
        con.execute("SELECT 1").fetchone()
    return {"status":"ok","mode":"simulation","interval_seconds":INTERVAL}

@app.post("/api/register", status_code=201)
def register(data: Register,response: Response):
    email, name, org = data.email.strip().lower(), data.name.strip(), data.organization.strip()
    if "@" not in email or "." not in email.rsplit("@",1)[-1] or len(name)<2 or len(org)<2:
        raise HTTPException(400,"Please enter a valid name, organization and email.")
    hashed = pw_hash(data.password)
    with connection() as con:
        con.execute("BEGIN IMMEDIATE")
        if PUBLIC_MODE and con.execute("SELECT COUNT(*) FROM users").fetchone()[0] >= PUBLIC_ACCOUNT_LIMIT:
            raise HTTPException(503, "The demonstration workspace limit has been reached.")
        try:
            org_id = con.execute("INSERT INTO organizations(name) VALUES (?)",(org,)).lastrowid
            user_id = con.execute("INSERT INTO users(org_id,name,email,password) VALUES (?,?,?,?)",(org_id,name,email,hashed)).lastrowid
        except sqlite3.IntegrityError:
            raise HTTPException(409,"That email is already registered.")
        save_state(con, org_id, sample(base_state()))
        set_session(con,response,user_id)
        return {"id":user_id,"name":name,"email":email,"organization":org,"org_id":org_id}

@app.post("/api/login")
def login(data: Login,response: Response):
    with connection() as con:
        row = con.execute("SELECT u.*,o.name organization FROM users u JOIN organizations o ON o.id=u.org_id WHERE u.email=?",(data.email.strip().lower(),)).fetchone()
        if not row or not valid_password(data.password,row["password"]):
            raise HTTPException(401,"Incorrect email or password.")
        set_session(con,response,row["id"])
        return {k:row[k] for k in ("id","name","email","organization","org_id")}

@app.post("/api/logout")
def logout(request:Request,response:Response):
    with connection() as con:
        try:
            claims=session_claims(request,con)
            con.execute("DELETE FROM sessions WHERE id=?",(claims["jti"],))
        except HTTPException:
            pass
    response.delete_cookie(COOKIE,path="/",secure=PUBLIC_MODE,httponly=True,samesite="strict")
    return {"ok":True}

@app.get("/api/me")
def me(user=Depends(current_user)):
    return user

@app.get("/api/simulation")
def simulation(user=Depends(current_user)):
    with connection() as con:
        return load_state(con,user["org_id"])

@app.post("/api/simulation/leak")
def leak(data:Fault,user=Depends(current_user)):
    with connection() as con:
        con.execute("BEGIN IMMEDIATE")
        state=load_state(con,user["org_id"])
        if state["fault"] == data.section:
            return state
        if state["fault"] is not None and data.section is not None:
            raise HTTPException(409,"Clear the existing simulated leak before injecting another.")
        state.update(fault=data.section,streak=0,event_id=None,lost_m3=0)
        # Next scheduled reading determines injection detection; clearing restores baseline immediately.
        if data.section is None:
            sample(state)
        save_state(con,user["org_id"],state)
        return state

@app.post("/api/simulation/reset")
def reset(user=Depends(current_user)):
    with connection() as con:
        con.execute("BEGIN IMMEDIATE")
        state=sample(base_state())
        save_state(con,user["org_id"],state)
        return state

@app.get("/api/incidents")
def incidents(user=Depends(current_user)):
    with connection() as con:
        return [dict(row) for row in con.execute("SELECT * FROM incidents WHERE org_id=? ORDER BY id DESC",(user["org_id"],)).fetchall()]

@app.post("/api/incidents/{incident_id}/resolve")
def resolve(incident_id:int,user=Depends(current_user)):
    with connection() as con:
        con.execute("BEGIN IMMEDIATE")
        state=load_state(con,user["org_id"])
        if state["event_id"] == incident_id and state["fault"] is not None:
            raise HTTPException(409,"Clear the simulated leak before resolving this incident.")
        cur=con.execute("UPDATE incidents SET resolved_at=COALESCE(resolved_at,?) WHERE id=? AND org_id=?",(utc(),incident_id,user["org_id"]))
        if not cur.rowcount:
            raise HTTPException(404,"Incident not found.")
        return {"ok":True}

def analysis_incident(con, incident_id, org_id):
    row = con.execute("SELECT * FROM incidents WHERE id=? AND org_id=?",
                      (incident_id, org_id)).fetchone()
    if row is None:
        raise HTTPException(404, "Incident not found.")
    return row

def cached_analysis(con, incident_id):
    row = con.execute("SELECT * FROM incident_analyses WHERE incident_id=?",
                      (incident_id,)).fetchone()
    if row is None:
        return None
    return {"model": row["model"], "generated_at": row["generated_at"],
            "report": json.loads(row["report"])}

def ai_config():
    try:
        return gemini.settings()
    except gemini.GeminiError:
        return "", ""

@app.get("/api/incidents/{incident_id}/analysis")
def get_analysis(incident_id: int, user=Depends(current_user)):
    with connection() as con:
        analysis_incident(con, incident_id, user["org_id"])
        return {"configured": bool(ai_config()[0]), "analysis": cached_analysis(con, incident_id)}

@app.post("/api/incidents/{incident_id}/analysis")
def analyze_incident(incident_id: int, user=Depends(current_user)):
    org_id = user["org_id"]
    with connection() as con:
        row = analysis_incident(con, incident_id, org_id)
        cached = cached_analysis(con, incident_id)
        if cached:
            return cached
        # Use only immutable numeric measurements from the stored incident.
        snapshot = {"mode": "simulation", "section": row["section"],
                    "flow_loss_percent": round(row["loss_pct"], 2),
                    "pressure_deficit_bar": round(row["pressure_drop"], 2),
                    "flow_loss_threshold_percent": 5,
                    "pressure_deficit_threshold_bar": 0.5,
                    "consecutive_samples": 3, "sample_interval_seconds": INTERVAL}
    key, model = ai_config()
    if not key:
        raise HTTPException(503, "Gemini is not configured. Ask the administrator to set GEMINI_API_KEY.")
    with AI_LOCK:
        if incident_id in AI_PENDING or not AI_CONCURRENCY.acquire(blocking=False):
            raise HTTPException(429, "An analysis is already running or the analyst is busy. Please retry shortly.")
        AI_PENDING.add(incident_id)
    try:
        with connection() as con:
            con.execute("BEGIN IMMEDIATE")
            cached = cached_analysis(con, incident_id)
            if cached:
                return cached
            now = time.time()
            con.execute("DELETE FROM ai_attempts WHERE attempted_at < ?", (now-86400,))
            total = con.execute("SELECT COUNT(*) FROM ai_attempts").fetchone()[0]
            own = con.execute("SELECT COUNT(*) FROM ai_attempts WHERE org_id=?", (org_id,)).fetchone()[0]
            recent = con.execute("SELECT 1 FROM ai_attempts WHERE org_id=? AND attempted_at > ?", (org_id, now-10)).fetchone()
            if total >= AI_DAILY_GLOBAL or own >= AI_DAILY_ORG or recent:
                raise HTTPException(429, "AI analysis limit reached. Try again later.")
            con.execute("INSERT INTO ai_attempts VALUES (?,?)", (org_id, now))
        # No database transaction is held during the external network request.
        try:
            report = gemini.generate(snapshot, key, model)
        except gemini.GeminiError as exc:
            raise HTTPException(502, str(exc)) from None
        generated_at = utc()
        with connection() as con:
            con.execute("INSERT INTO incident_analyses VALUES (?,?,?,?)",
                        (incident_id, model, generated_at, json.dumps(report)))
        return {"model": model, "generated_at": generated_at, "report": report}
    finally:
        with AI_LOCK:
            AI_PENDING.discard(incident_id)
            AI_CONCURRENCY.release()

if DIST.exists():
    app.mount("/assets",StaticFiles(directory=DIST / "assets"),name="assets")
    @app.get("/{path:path}",include_in_schema=False)
    def frontend(path:str):
        if path.startswith("api/"):
            raise HTTPException(404)
        item=(DIST/path).resolve()
        if item.is_file() and item.is_relative_to(DIST.resolve()):
            return FileResponse(item)
        return FileResponse(DIST/"index.html")
else:
    @app.get("/")
    def not_built():
        return {"message":"Frontend is not built. Run npm install and npm run build in frontend, then restart the backend."}

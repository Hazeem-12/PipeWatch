# PipeWatch — Pipeline Intelligence

A localhost hackathon prototype for intelligent crude oil pipeline monitoring, built for Hazeem. The goal is to demonstrate early detection of suspected leaks, section localization, visualization, incident management and economic loss estimation. All infrastructure and sensor measurements are simulated.

## Run on Windows (recommended)

1. Extract the ZIP into a folder such as Documents/PipeWatch.
2. Make sure Python 3.10 or newer is installed. On the first run, internet is needed to install FastAPI and Uvicorn. No Node.js installation is required just to run this packaged build.
3. Double-click **START_PIPEWATCH.bat** inside PipeWatch. Give the first setup a minute to install the lightweight backend.
4. Your browser opens at **http://127.0.0.1:8000**. If it does not, enter that address in Chrome or Edge.
5. Create your own organization account, or sign in after you have registered. Use a demo email address and a password with at least 8 characters.
6. Keep the terminal open while using the site. Press Ctrl+C to shut it down. Your database is saved locally under backend/data.

If you prefer PowerShell, from the extracted PipeWatch folder:

```powershell
py -3 -m venv .venv
.\.venv\Scripts\python.exe -m pip install -r backend\requirements.txt
.\.venv\Scripts\python.exe launch.py
```

Linux/macOS: run `bash start.sh`. With Docker installed, optionally run `docker compose up --build`. The Docker configuration binds published access to localhost only.

## Hackathon demonstration

- Register an organization (for example, Delta Energy), create a password and access your private workspace.
- Open the pipeline overview. Five stations report flow, pressure and temperature every two seconds.
- Orbit the 3D pipeline, zoom to inspect valves and tanks, and click station labels. Select **Cutaway** to see a moving animated oil stream. Use the reset camera button; Lite graphics disables shadows and reduces render resolution.
- Select section 3 and click **Simulate leak**. Dark oil is animated escaping the pipeline. The engine checks real simulated flow and pressure values, progressing from suspected to detected after three consecutive abnormal samples (approximately six seconds).
- Review the leak alert and open the incident register. An automatically recorded incident includes detection time, section and economic data.
- Clear the simulated fault, then resolve the incident. Reset restores normal simulation state while retaining incident records.
- Open Economic impact and adjust assumed flow rate, loss percentage, duration and price per barrel.

## Engineering model

- Five sensors, four sections. Upstream flow varies slightly around 120 m³/h; normal pressure starts around 10.5 bar and falls 0.3 bar each station. Temperature is around 38°C.
- Injection introduces a simulated 12% flow decrease and 1.25 bar pressure deficit downstream.
- For each adjacent station, calculate flow loss = max(0, (inlet - outlet) / inlet × 100). Also compare downstream pressure with its expected baseline. Both flow loss > 5% and deficit > 0.5 bar must persist for three consecutive samples.
- The server stores an incident once per confirmed event and accumulates simulated oil loss every two seconds. The calculation uses 1 m³ = 6.28981 barrels.
- The calculator uses constant inlet flow × percentage flow loss × duration × conversion × user-supplied price. The price is an assumption, not a live commodity quotation.
- These are demo thresholds, not certified industrial safety criteria. Leak estimates do not account for transient hydraulics, compressibility, sensor uncertainty, real pipeline geometry, cleanup, or repair costs. This is not operational safety software.

## Implementation

- Frontend: React 19, TypeScript, Vite, Framer Motion, Lucide icons, native Canvas for charts and Three.js with OrbitControls. Three.js is loaded only on the dashboard.
- Backend: FastAPI with SQLite. Passwords are PBKDF2-SHA256 hashed with individual salts and 600,000 iterations. The local session uses a signed JWT in an HttpOnly SameSite cookie with a revocable server-side session. Accounts are isolated by organization (one account creates one workspace in this prototype).
- The backend owns the simulation and updates it on a two-second scheduler; the browser polls the API rather than connecting to a WebSocket. This keeps setup simple. All endpoints except health and authentication require an authenticated session.
- The landing photograph is a generated industrial illustration, not a photograph of a verified real facility. The live 3D equipment is procedural geometry with metallic materials, lighting, terrain, oil particles and shadows. It is a representative digital twin, not a CAD model or computational fluid dynamics simulation. Asset generated with built-in image generation, using a wide photorealistic Nigerian Niger Delta crude oil pumping/storage terminal, tropical forest, steel pipelines, daylight, neutral steel/olive colors, no text/logos/people. Asset path: frontend/public/assets/oil-terminal.webp. The image has been compressed for the local build.
- Local HTTP authentication is deliberately scoped to localhost. Do not expose the application publicly without HTTPS, stronger production authentication controls, rate limiting, security review, and deployment hardening.

## Develop and customize

The archive includes both source and the compiled website (frontend/dist). Node.js is only necessary when modifying/rebuilding the frontend.

Terminal 1:

```powershell
py -3 -m venv .venv
.\.venv\Scripts\python.exe -m pip install -r backend\requirements.txt
.\.venv\Scripts\python.exe -m uvicorn backend.main:app --reload --host 127.0.0.1 --port 8000
```

Terminal 2:

```powershell
cd frontend
npm ci
npm run dev
```

Open http://127.0.0.1:5173 while developing. Vite proxies API requests to the local FastAPI server. Run `npm run build` after modifications, then restart the backend to serve its compiled output at port 8000.

## Tests

```powershell
.\.venv\Scripts\python.exe -m pip install httpx
.\.venv\Scripts\python.exe tests/test_backend.py
cd frontend
npm run lint
npm run build
```

The backend test covers authentication, unauthorized access, duplicate signup, the three-sample detection rule, single incident creation, clearing/resolve, reset and cross-organization isolation. To explore API docs, visit http://127.0.0.1:8000/docs.

## Troubleshooting

- If port 8000 is already in use, stop the other local backend first.
- If Python is not recognized, install Python and enable its PATH option, then reopen the terminal.
- If the 3D environment is slow, choose Lite graphics. Browser WebGL/hardware acceleration must be available for the interactive scene; the monitoring UI works even without WebGL.
- To reset an account and all its data permanently, stop the backend and delete backend/data/pipewatch.sqlite3. This operation is irreversible, so back up the database first if you want to retain incident records.

## Public hackathon hosting (Render)

The cloud version uses the same compiled frontend and FastAPI backend in a single Docker web service. Its container reads the hosting provider's PORT environment variable (default 8000 for local Docker), runs as a non-root user, and uses /api/health for readiness checks. Set PIPEWATCH_PUBLIC=1 on the HTTPS-hosted service to enable secure session cookies, browser origin checks, a basic sign-in and registration rate limit, security headers and a maximum of 50 demo accounts. The localhost launcher retains local HTTP support when that variable is unset.

Render's free service uses an ephemeral filesystem and may sleep when idle. The demo's SQLite data, accounts and incidents can be lost on a restart or redeploy. Do not enter sensitive or real operational data. Use dedicated persistent storage and review security, scaling and abuse controls before any production use.

Public-mode regression test: `python tests/test_public.py` (install httpx if needed).

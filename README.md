<div align="center">

# PipeWatch

**Pipeline Intelligence & Leak Detection**

An interactive digital twin for monitoring simulated crude oil pipelines, identifying suspected leaks and estimating their economic impact.

[![Live Demo](https://img.shields.io/badge/Live_Demo-PipeWatch-245441?style=for-the-badge)](https://pipewatch.onrender.com)
[![React](https://img.shields.io/badge/React-19-20232A?logo=react)](https://react.dev/)
[![FastAPI](https://img.shields.io/badge/FastAPI-Python-009688?logo=fastapi)](https://fastapi.tiangolo.com/)
[![Docker](https://img.shields.io/badge/Docker-Containerized-2496ED?logo=docker&logoColor=white)](https://www.docker.com/)
[![Render](https://img.shields.io/badge/Render-Deployed-20232A?logo=render)](https://pipewatch.onrender.com)

[Try the live demo](https://pipewatch.onrender.com) · [Features](#features) · [Architecture](#system-architecture) · [Local setup](#getting-started)

</div>

[![PipeWatch landing page](docs/screenshots/home.webp)](https://pipewatch.onrender.com)

## Overview

Oil pipeline leaks can result in product loss, environmental damage and costly disruptions. PipeWatch is a petroleum engineering hackathon prototype that demonstrates how software can help operators recognize abnormal flow and pressure patterns, localize a suspected leak, record an incident and estimate the value of lost crude oil.

The application combines a responsive web dashboard, an animated 3D pipeline, a server-side sensor simulator and organization-specific workspaces. It is designed as a demonstration of the monitoring workflow without requiring physical sensors or access to operational infrastructure.

> **Live demo:** [https://pipewatch.onrender.com](https://pipewatch.onrender.com)
>
> Create a demo account to explore the dashboard. The free hosting instance can take a little time to wake up after inactivity. Use fictional organization details and a unique demo password.

## Features

| Capability | Description |
| --- | --- |
| Live monitoring | Five simulated stations and four pipeline sections; flow, pressure and temperature refresh every 2 seconds. |
| Interactive digital twin | Orbit and zoom around 3D tanks, pumps, valves and pipelines. Cutaway mode visualizes oil flow. |
| Leak detection | Inject a fault into a selected section and watch the backend evaluate persistent flow loss and pressure deficit. |
| Incident management | Record one incident per confirmed simulated event, review its details and resolve it after clearing the fault. |
| Economic impact | Estimate lost oil volume and revenue using flow, loss percentage, duration and an assumed price per barrel. |
| Authentication | Register and sign in to an isolated organization workspace using a password and session cookie. |
| Cloud deployment | A Dockerized application hosted on Render, with an HTTPS endpoint, health checks and automatic deployments from GitHub. |

## Screenshots

The images below are actual screenshots captured from the application with fictional data in a local demonstration workspace, not designs or mockups.

### Live monitoring dashboard

![PipeWatch dashboard with normal flow, interactive 3D pipeline and station readings](docs/screenshots/dashboard.webp)

### Confirmed simulated leak

![Leak alert highlighting section 03, abnormal flow loss and detection progress](docs/screenshots/leak.webp)

### Incident register

![Incident register showing a resolved simulated pipeline leak](docs/screenshots/incidents.webp)

### Economic impact calculator

![Scenario calculator estimating the volume and value of simulated oil loss](docs/screenshots/impact.webp)

## How the detection works

The backend generates synthetic measurements every two seconds. Each adjacent station pair represents one monitored pipeline section.

1. Calculate the difference between upstream and downstream flow as a percentage of upstream flow.
2. Compare the downstream pressure reading with its expected baseline.
3. Mark the section as suspected when flow loss exceeds **5%** and pressure deficit exceeds **0.5 bar**.
4. In an injected fault scenario, confirm the event after both conditions persist for **three consecutive samples** (approximately six seconds).
5. Save one incident and update the estimated cumulative oil loss until the simulated fault is cleared.

```text
Flow loss (%) = max(0, (Q_in - Q_out) / Q_in × 100)
Pressure deficit (bar) = max(0, expected pressure - measured pressure)

Estimated lost volume (m³) = inlet flow (m³/h) × loss fraction × duration (h)
Estimated oil value (USD)  = lost volume (m³) × 6.28981 bbl/m³ × price (USD/bbl)
```

The sample scenario uses approximately 120 m³/h inlet flow, 38°C temperature and a normal pressure gradient from 10.5 bar at the first station. An injected fault introduces a 12% flow reduction and a 1.25 bar pressure deficit downstream.

These are illustrative thresholds and estimates, not validated industrial safety criteria.

## System architecture

```mermaid
flowchart TD
    U["Operator / browser"] <-->|"HTTPS · same-origin HTTP API"| R["Render web service"]
    subgraph D["Docker container"]
        F["FastAPI + Uvicorn"]
        UI["Built React frontend · Three.js"]
        S["2-second simulation scheduler"]
        E["Leak detection and incident logic"]
        DB[("SQLite")]
        F -->|"Serves HTML, JS and assets"| UI
        F <-->|"Reads and updates"| DB
        S --> E
        E <-->|"Readings, state and incidents"| DB
        F --> S
    end
    R <--> F
    G["GitHub · main branch"] -->|"Automatic deployment"| R
```

The browser polls the API to receive current sensor and incident data. Simulation state and leak detection run on the server, so the 3D scene is a visualization of backend state rather than the source of sensor readings. One account creates one organization workspace.

### Technology stack

| Layer | Technologies |
| --- | --- |
| Frontend | React 19, TypeScript, Vite, CSS, Framer Motion, Lucide icons |
| Visualization | Three.js, OrbitControls, Canvas charts |
| Backend | Python, FastAPI, Uvicorn |
| Data | SQLite |
| Authentication | Salted PBKDF2-SHA256 password hashing, signed JWT and revocable server-side sessions |
| DevOps | Git, GitHub, Docker, Docker Compose, Render |
| Quality | Python unittest, FastAPI TestClient, TypeScript checks, oxlint |

## Try the demo

1. Open [PipeWatch](https://pipewatch.onrender.com) and create a demo workspace.
2. Inspect the live readings and explore the interactive 3D digital twin.
3. Select **Section 03** and choose **Simulate leak**.
4. Wait for the detection progress to reach 3/3 and the confirmed alert to appear.
5. Clear the simulated fault, open the incident register and resolve the recorded incident.
6. Open **Economic impact** and adjust the scenario assumptions to estimate potential product loss.

## Getting started

### Prerequisites

- Python 3.10 or newer
- Git (to clone the repository)
- Node.js and npm only if modifying the frontend
- Docker and Docker Compose (optional alternative)

The repository includes the compiled frontend in `frontend/dist`. Node.js is not required to run that build.

```bash
git clone https://github.com/Hazeem-12/PipeWatch.git
cd PipeWatch
```

If the repository is private, sign in with an authorized GitHub account before cloning.

### Windows (PowerShell)

Double-click `START_PIPEWATCH.bat`, or run these commands from the project root:

```powershell
py -3 -m venv .venv
.\.venv\Scripts\python.exe -m pip install -r backend\requirements.txt
.\.venv\Scripts\python.exe -m uvicorn backend.main:app --host 127.0.0.1 --port 8000
```

Open [http://127.0.0.1:8000](http://127.0.0.1:8000). If port 8000 is occupied, use `--port 8001` and open [http://127.0.0.1:8001](http://127.0.0.1:8001) instead. Keep the terminal open; press Ctrl+C to stop the server.

### Linux / macOS

```bash
bash start.sh
```

### Docker

```bash
docker compose up --build
```

The Compose configuration publishes port 8000 on localhost and uses a named volume for the SQLite database. Open [http://127.0.0.1:8000](http://127.0.0.1:8000).

### Develop the frontend

Keep the backend running on port 8000. From a separate terminal:

```bash
cd frontend
npm ci
npm run dev
```

Open [http://127.0.0.1:5173](http://127.0.0.1:5173). Vite forwards API requests to the backend. After making frontend changes, run `npm run build` to update the compiled website served by FastAPI.

## API reference

Local interactive API documentation: [http://127.0.0.1:8000/docs](http://127.0.0.1:8000/docs).

| Method | Path | Purpose |
| --- | --- | --- |
| GET | `/api/health` | Health and readiness check |
| POST | `/api/register` | Create a demo workspace and account |
| POST | `/api/login` | Establish a session |
| POST | `/api/logout` | End and revoke the session |
| GET | `/api/me` | Retrieve authenticated user and organization |
| GET | `/api/simulation` | Get readings, section states and history |
| POST | `/api/simulation/leak` | Inject a fault (`section: 1–4`) or clear it (`section: null`) |
| POST | `/api/simulation/reset` | Restore normal simulation while preserving incident history |
| GET | `/api/incidents` | List organization incidents |
| POST | `/api/incidents/{incident_id}/resolve` | Resolve a cleared incident |
| GET | `/api/incidents/{incident_id}/analysis` | Read a saved Gemini report and configuration status |
| POST | `/api/incidents/{incident_id}/analysis` | Generate or retrieve an incident analysis |

Monitoring and incident endpoints require an authenticated session. Public mode disables the interactive API documentation.

## Repository structure

```text
PipeWatch/
├── backend/
│   ├── main.py                  # API, authentication and simulation
│   └── requirements.txt
├── frontend/
│   ├── src/
│   │   ├── main.tsx             # Application and monitoring dashboard
│   │   ├── PipelineScene.tsx    # Interactive 3D pipeline
│   │   ├── styles.css
│   │   └── types.ts
│   ├── public/assets/
│   ├── dist/                    # Compiled frontend served by FastAPI
│   └── package.json
├── docs/screenshots/             # Actual application captures
├── tests/                        # Backend and public mode regression tests
├── Dockerfile
├── compose.yaml
├── START_PIPEWATCH.bat
├── start.sh
├── launch.py
└── README.md
```

## Testing

From the project root with the Python environment activated:

```bash
python -m pip install -r backend/requirements.txt httpx
python tests/test_backend.py
python tests/test_public.py

cd frontend
npm ci
npm run lint
npm run build
```

Backend tests cover authentication, organization isolation, the three-sample detection rule, single incident creation, resolution and reset. The public-mode regression test checks HTTPS cookie flags, origin controls, logout and authentication throttling.

## Deployment

The live demo uses a single Render Docker web service. The container runs as a non-root user and serves the compiled frontend and API from the same origin.

| Setting | Value |
| --- | --- |
| Runtime | Docker |
| Deploy branch | `main` |
| Environment variable | `PIPEWATCH_PUBLIC=1` |
| Port | Render-provided `PORT` (local default: 8000) |
| Health check | `/api/health` |
| Auto-deploy | Enabled for GitHub commits |

Public mode enables Secure, HttpOnly, SameSite session cookies, browser origin checks, basic authentication endpoint rate limiting, security headers and a maximum of 50 demo accounts.

**Hosting limitations:** Render's free service can sleep when idle. Its filesystem is ephemeral, so SQLite accounts and incidents can be lost on restart or redeployment. Do not enter sensitive data. Production deployment would require durable storage, stronger authentication and operational security reviews.

## Scope and future improvements

- This is a hackathon simulation, not a production leak detection or safety system. No physical pipeline or sensor is connected.
- The landing image is AI-generated; the 3D scene uses procedural geometry and represents an illustrative facility, not a surveyed or CAD-accurate model.
- Economic estimates assume constant flow, loss and price; they exclude repair, cleanup, environmental damages and transient hydraulics.
- Future work: integrate real sensor feeds, validate detection against field data, add a persistent database and role-based access, and improve observability and deployment automation.

---

**Hazeem · Petroleum engineering hackathon project**

[Live application](https://pipewatch.onrender.com) · [GitHub repository](https://github.com/Hazeem-12/PipeWatch)

## Google Gemini incident analyst

PipeWatch's existing deterministic detector is unchanged. After a confirmed simulated incident, open **AI Pipeline Incident Analyst** on Live monitoring or Incident register, select the incident and click **Generate AI analysis**. Gemini explains the saved detection-time flow and pressure imbalance, potential impacts and review points. Output is advisory only; it does not decide whether a leak exists, operate equipment, or resolve incidents.

### Configure securely on Render

1. Create a Gemini API key in [Google AI Studio](https://aistudio.google.com/apikey).
2. In the existing PipeWatch Render web service, open **Environment** and add `GEMINI_API_KEY` with the key as its value. Do not commit it, put it in a Vite variable or share it in chat.
3. Optional: set `GEMINI_MODEL` to a supported Gemini model ID available to your Google project. Default: `gemini-3.5-flash-lite`.
4. Save the variables and deploy the updated code. Open the dashboard, simulate a leak, wait for confirmation and generate an analysis.

Without a key, leak simulation, detection, incident management and economics continue normally. The analyst shows a configuration message. Only synthetic section number, saved flow loss, pressure deficit and detection thresholds are transmitted to Google; no user names, email addresses, passwords or organization details are sent. AI reports are saved against their source incident and reused rather than regenerated. The public demo limits attempted generation to 6 per organization and 30 globally per rolling 24 hours, with a short per-organization cooldown and at most two simultaneous requests; these limits and reports reset if the ephemeral SQLite database is lost. Google project quotas and pricing still apply. No claim is made that the model or API is always free.

For local use, set the environment variable securely in the shell that launches the backend (do not commit a secret). To test without credentials, run `python tests/test_ai.py` with the existing test dependency `httpx` installed; these tests mock Google responses, including failure cases. Live generation requires a real configured key.

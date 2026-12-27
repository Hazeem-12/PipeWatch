# PipeWatch 2.0 backend foundation

This is the independent development API on the `pipewatch-2.0` Git branch.
The original Dockerfile, backend/main.py and frontend remain unchanged.
Never point this service at the original website or reuse its data.

## Database

Apply `backend/migrations/0001_pipewatch_v2.sql` once to an empty PostgreSQL database with PostGIS, using a direct migration/owner connection. It has already been applied to the dedicated Neon development database called `pipewatch2`.
The runtime uses the non-admin `pipewatch_app` read/write role scoped to the `pipewatch` schema. App authorization is enforced by backend membership checks and tenant-scoped foreign keys. This is a development foundation, not an industrial system.

Set the following environment variables securely in the **new** service only:

| Name | Value |
| --- | --- |
| DATABASE_URL | Pooled connection string for the runtime role, never commit this |
| PIPEWATCH_V2_PUBLIC | 1 for HTTPS, 0 for local development only |
| PIPEWATCH_V2_APP_ORIGIN | Exact trusted frontend origin including scheme, e.g. http://127.0.0.1:8001 |

TLS is verified for remote PostgreSQL connections. The API fails closed if the connection string is missing or the database name is wrong. No automatic fallback to SQLite and no runtime schema migrations.

## Start locally

Install `backend/requirements-v2.txt` in a Python 3.12 virtual environment.
Set the environment variables using your shell's secret/configuration mechanism, then run:

```sh
python -m uvicorn backend.v2:app --host 127.0.0.1 --port 8001
```

Use `Dockerfile.v2` for the separate Render service. Do not change the existing Render service or its branch.

## API

- GET /api/v2/health: check database, schema and PostGIS.
- POST /api/v2/auth/register: register with name, email, password, organization; create the organization and admin membership atomically.
- POST /api/v2/auth/login: authenticate with email and password.
- POST /api/v2/auth/logout: revoke the current session.
- GET /api/v2/me: current user and authorized organizations.
- GET /api/v2/organizations: user's organizations.
- POST /api/v2/organizations: create another workspace.
- GET /api/v2/organizations/{org_id}: member-only workspace details.
- GET /api/v2/organizations/{org_id}/members: admin-only member listing.

The API uses opaque, hashed session tokens and HTTP-only, secure cookies in public HTTPS mode.
Google OAuth and private pipeline mapping are implemented in the sections below. Password-based email verification, team invitations, role changes, simulation, notifications and the AI agent are forthcoming.
New account and workspace counts are capped for initial free-tier development.

## Test

```sh
python -m unittest discover -s tests -p test_v2.py -v
```

These tests cover authentication primitives, configuration failure, cookie flags, origin protection, safe validation errors and membership enforcement. A real database integration test is needed before public release.


## Google Sign In (development)

A staging login page is served at the development service root. Existing password login remains available. Google OIDC uses an authorization code with PKCE, short-lived signed state, a nonce, and server-side RS256 identity token verification. Only identity scopes (openid, email, profile) are requested. Tokens are not persisted; a normal PipeWatch session is issued after verification.

### Set up Google Cloud

1. Open https://console.cloud.google.com/auth/overview in a Google Cloud project used for PipeWatch 2.0.
2. Configure the Google Auth Platform branding and audience. For development, choose External and keep the app in Testing; add your own Google account under Test users.
3. Create an OAuth client of type Web application. Set its authorized redirect URI exactly to:
   `https://pipewatch-v2-dev.onrender.com/api/v2/auth/google/callback`
   No JavaScript origins are required by this server-side flow.
4. In Render, open only the `pipewatch-v2-dev` service, Environment, and set `GOOGLE_CLIENT_ID` and `GOOGLE_CLIENT_SECRET`. Do not commit them or paste them into chat. Redeploy this service. Its existing database and origin settings must remain intact.
5. Open https://pipewatch-v2-dev.onrender.com/ and choose Continue with Google. Check that a new private workspace appears. Sign out and sign in with the same Google account again; the same workspace should appear.

If the Google email already has an existing password account, use password login instead. Automatic email-based account linking is intentionally blocked; an explicit account-linking workflow can be added later. Google-only accounts have no password unless a separate verified password setup feature is implemented.

The staging interface is not the finished dashboard. No original PipeWatch service, database or main branch changes are needed. Without the OAuth client environment variables, Google sign-in remains unavailable and password login continues to work.

Run local tests: `python -m unittest discover -s tests -p 'test_v2*.py'`. Tests use synthetic signing keys and mocked Google exchanges; real-provider testing requires a configured OAuth client and an approved Google test account.

## Geographic pipeline editor (development)

After signing in, select **Open pipeline maps**. Choose an organization, draw a route by clicking the map or entering WGS84 coordinates, and mark its monitoring stations. The first and last vertices are required stations. Saving creates the pipeline, stations and neighboring sections in one PostgreSQL transaction. PostGIS calculates the stored route's geographic length. Preview length is an approximation.

The new mapping API uses `/api/v2/organizations/{org_id}/pipelines` (GET/POST) and `/api/v2/organizations/{org_id}/pipelines/{pipeline_id}` (GET/PUT). All reads and writes verify workspace membership. Only admins and engineers can create or edit. Development limits: 25 pipelines per workspace, 100 distinct route vertices, 20 stations. Edits preserve station identities and count and are blocked when monitoring data already exists; revision checking prevents overwriting another edit. No deletion endpoint. No external basemap receives the saved pipeline GeoJSON; the browser requests map tiles for the viewed area, so the provider can infer approximate viewed locations. Use private/self-hosted basemaps before handling sensitive operational infrastructure.

Leaflet 1.9.4 and Protomaps Leaflet 5.1.0 are installed during the Docker build and served from the same origin. Canvas rendering avoids a WebGL dependency. Basemap tiles come from OpenFreeMap (OpenStreetMap/OpenMapTiles attribution); no API key or paid mapping account. This third-party community service is best effort. If the basemap/renderer is unavailable, use manual WGS84 coordinate entry. For local development, install the renderers with `npm install --prefix /tmp/pipewatch-maps leaflet@1.9.4 protomaps-leaflet@5.1.0`, create `backend/v2_web/vendor` and copy `dist/leaflet.js`, `dist/leaflet.css` and `dist/protomaps-leaflet.js` from the respective packages into it. Do not commit bundled vendor files. The sample route is fictional and not actual pipeline infrastructure.

The map is still a staging interface. Sensor simulation, leak indicators, emergency notifications and Gemini chat are separate forthcoming phases. Mapping does not connect to real hardware, validate actual asset locations or perform emergency dispatch.

## Geographical leak simulation (development)

Select any saved simulation pipeline in the map page and choose **Start simulation**. The server generates readings using its actual ordered station IDs, not the legacy fixed five-station pipeline. Select a section, inject a fictional leak, then observe the mapped segment turn amber (suspected) and red (confirmed). The existing rule requires simultaneous flow loss above 5% and downstream pressure deficit above 0.5 bar for three consecutive timed samples. Clearing a fault restores normal readings but leaves the incident open until explicitly resolved.

API: GET `/api/v2/organizations/{org_id}/pipelines/{pipeline_id}/simulation` for a read-only snapshot, POST the same path plus `/start`, `/tick`, `/pause`, `/leak` with section number, or `/clear`. POST `/api/v2/organizations/{org_id}/pipelines/{pipeline_id}/incidents/{incident_id}/resolve` after clearing. Admins, engineers and operators may control simulations; viewers may only read. Every write locks the tenant-scoped pipeline transaction. The unique active-section database constraint prevents duplicate incidents; resolving preserves history.

To fit free-tier hosting, the active visible browser requests a server tick about every two seconds. The server samples no faster than every two seconds, regardless of number of tabs, pauses after inactivity (30 seconds) or 180 timed samples per run, and does not invent readings for offline time. Resume explicitly. Current station readings, per-section streaks, accumulated simulated loss, and the latest 60 inlet/outlet readings are saved in JSONB state, rather than writing unbounded synthetic telemetry rows. Incident records persist separately in PostgreSQL. A simulated incident does not imply an actual failure, and the sample-derived estimate is not a validated engineering calculation. No emergency notifications, hardware control, real equipment or continuous background monitoring in this phase.

## In-app emergency notifications
When a new simulated leak is confirmed, incident creation and notification delivery occur in one PostgreSQL transaction. Existing notification tables are used, so no new migration is needed. Each current organization member receives one inbox record per incident by default, unless they disable in-app alerts. Subsequent samples update loss but do not create duplicate alerts. Earlier incidents are not retroactively notified.
The private `/notifications` inbox displays incident details, source, timestamps, and links to the relevant saved pipeline. Marking an alert read does not resolve the incident. The map unread count refreshes on newly observed incidents and periodically while visible. The inbox refreshes every 15 seconds while visible. Email, SMS, external push, and WhatsApp are not configured. No notification occurs while the request-driven simulation is paused/offline. This is a demonstration, not a real emergency dispatch system.

## Gemini conversational assistant
The dedicated `/assistant` page provides private per-user, per-organization conversation history, new chats, delete controls and optional pipeline context. Set `GEMINI_API_KEY` in the isolated v2 Render service (or link the existing Gemini environment group). Optional `GEMINI_MODEL` overrides the existing server-side model default. The app never returns the key. Before each request the user opts in to send the prompt, recent chat history and optional synthetic readings to Google; account details, route coordinates and station names are not automatically sent. Never include real operational or private data. The model cannot change or control simulation state. Limits: 20 conversations per workspace/user, 20 turns per conversation, 10 requests per user and 50 globally per rolling day. Provider errors are shown explicitly; no fabricated answers. Chat is disabled if the key is absent. The canceled email feature remains disconnected; in-app alerts continue as before.

## Responsive December redesign

The public homepage retains the existing facility image and logo, shows one synthetic dashboard preview, and has a minimal footer. Registration supports password confirmation and Google sign in; authenticated members go straight to the dashboard. The workspace shell has collapsible desktop navigation, a mobile menu, focused Monitoring and Incidents views, and the existing floating Gemini chat. All simulation operations use the existing tenant-scoped API.

The Settings page uses authenticated endpoints for viewing/updating the user's profile, renaming workspaces (admin only), creating workspaces and changing a password. A password change revokes prior sessions and establishes a new session. Google-only users manage their password through Google.

Optional email password recovery is **disabled by default**. To activate it later, configure the existing Brevo transactional sender (`BREVO_API_KEY`, `PIPEWATCH_EMAIL_FROM`), the verified HTTPS `PIPEWATCH_V2_APP_ORIGIN` and a separate high-entropy `PIPEWATCH_PASSWORD_RESET_SECRET` in the Version 2 service only. Do not commit secrets. Reset links expire after 15 minutes, become invalid after the password hash changes, and revoke previous sessions on use. Responses do not disclose account eligibility; in-process limits bound request and send attempts. No schema migration is required; in-app notifications and the canceled emergency email delivery are unchanged. Real email delivery requires a verified sender and independent provider testing.

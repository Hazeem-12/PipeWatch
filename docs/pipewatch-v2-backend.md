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
Email verification and Google OAuth are not implemented yet. The four membership roles are represented in the schema and access checks; invites, role changes, pipeline data endpoints, mapping, simulation, notifications and the AI agent come in later phases.
New account and workspace counts are capped for initial free-tier development.

## Test

```sh
python -m unittest discover -s tests -p test_v2.py -v
```

These tests cover authentication primitives, configuration failure, cookie flags, origin protection, safe validation errors and membership enforcement. A real database integration test is needed before public release.

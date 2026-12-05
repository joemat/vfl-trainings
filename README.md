# Running Best Times (vfl-trainings)

Multi-user web application that determines the fastest contiguous sections over 1, 5, 10 and 20 km from Garmin Connect activities
(unofficial integration via [`garminconnect`](https://github.com/cyberjunky/python-garminconnect) 0.3.21) or imported FIT files
(default: last 365 days, alternatively the last calendar year).

**Stack:** FastAPI · SQLAlchemy 2 · Alembic · PostgreSQL · Celery/Redis · React/TypeScript/Vite · pytest · Vitest.

## Structure

```
backend/app/
  api/         HTTP (FastAPI, schemas, auth/CSRF dependencies)
  services/    Business logic (auth, connections, import, jobs, queries)
  db/          Models and sessions        security/  Argon2id, AES-GCM, rate limits
  analysis/    Best-efforts algorithm (no Garmin dependency)   fit/  FIT parser
  providers/   Provider interface + Garmin adapter (the only place that touches the library)
  worker/      Celery tasks
backend/alembic/   Migrations        frontend/   React app        docs/best-efforts.md
```

## Local start (Docker Compose)

```bash
cp .env.example .env
# Set POSTGRES_PASSWORD and generate a key:
docker compose build backend
docker compose run --rm --no-deps -e TOKEN_ENCRYPTION_KEY=x backend \
  python -c "from app.security.crypto import generate_key; print(generate_key())"
# Enter the output as TOKEN_ENCRYPTION_KEY in .env
docker compose up --build
```

UI: http://localhost:5173 · API: http://localhost:8000/api/v1 (OpenAPI at `/docs`, outside production only).

## Tests and linting

```bash
cd backend && pip install -e ".[dev]" && pytest && ruff check . && ruff format --check . && mypy app
cd frontend && npm install && npm run typecheck && npm test && npm run build
```

Backend tests run without Garmin access (mock provider) on SQLite; the migration was additionally verified against PostgreSQL 16
(`alembic upgrade head`, `alembic check`).

## Configuration (environment variables)

| Variable | Meaning |
|---|---|
| `APP_ENV` | `development` / `production`. In production, keys and `COOKIE_SECURE=true` are mandatory, docs are off |
| `DATABASE_URL`, `REDIS_URL` | Connections |
| `TOKEN_ENCRYPTION_KEY` | AES-256-GCM key (kept outside the DB); several comma-separated for rotation (the first one encrypts) |
| `COOKIE_SECURE`, `COOKIE_SAMESITE` | Cookie flags (`lax`/`strict`) |
| `ALLOWED_ORIGINS` | Allowed origins for write requests |
| `MAX_FIT_UPLOAD_BYTES` | Upload limit (default 10 MiB) |
| `SYNC_MAX_NEW_ACTIVITIES`, `SYNC_REQUEST_DELAY_SECONDS`, `PROVIDER_RETRY_*` | Sync cap, delay, backoff |
| `RATE_LIMIT_ENABLED` | Rate limits on/off |

## API (`/api/v1`)

Cookie session (`HttpOnly`); write requests require `X-CSRF-Token` (from `GET /auth/session` or login).

| Endpoint | Purpose |
|---|---|
| `POST /auth/register`, `/auth/login`, `/auth/logout`, `GET /auth/session` | Account/session |
| `GET /garmin/status`, `POST /garmin/connect`, `POST /garmin/mfa`, `POST /garmin/sync`, `DELETE /garmin` | Garmin connection, sync (job), disconnect (deletes tokens) |
| `POST /imports/fit` | FIT import (job) |
| `GET /jobs`, `GET /jobs/{id}` | Job status |
| `GET /best-efforts?period=last_365_days\|last_calendar_year` | Best efforts |
| `GET /activities`, `GET /activities/{id}` | Activities |
| `DELETE /account/data`, `DELETE /account` | Delete data or account |
| `GET /health` | Health |

## Security

- Passwords: Argon2id. Garmin passwords are held in memory only for the login attempt and are never stored or logged.
- Garmin tokens: AES-256-GCM (user ID as AAD), key from the environment; "Disconnect" deletes them.
- Server-side sessions, cookie `HttpOnly`, `SameSite`, `Secure` in production; CSRF token + origin check; rate limits on login, registration, Garmin connect/MFA/sync, import and deletion.
- Every query is restricted to `user_id` (tests in `backend/tests/test_tenancy.py`); foreign IDs return 404.
- Logs/error messages are redacted; library errors are only translated into fixed status codes.
- Operational limits: run behind a reverse proxy with HTTPS. Without Redis the rate limiter is process-local. There is no email verification and no password reset.
- Accepted trade-off: `POST /auth/register` answers `409` for an already registered email, so registered addresses can be enumerated. Without email verification a response that is identical for new and existing addresses cannot also log the new user in; the endpoint is rate limited per IP (10/hour) instead.
- Jobs: the Celery task has a soft (25 min) and hard (30 min) time limit. A job whose worker died is marked `failed` (`interrupted`) on redelivery or when the user starts the next sync; only one Garmin sync per user can be active (partial unique index).

## Known limitations of the unofficial Garmin integration

- No official Garmin API; the library can break at any time due to Garmin changes, Cloudflare, CAPTCHA or rate limits (HTTP 429). There is **no workaround**; on errors a message is shown, and FIT import is the alternative.
- MFA is only supported via the library flow (the code is sent by Garmin during login, then `POST /garmin/mfa`); a separate "request challenge" does not exist.
- No proven server-side token revocation; "Disconnect" only deletes the tokens locally.
- Only runs are loaded (max. 100 new per job, with pauses); 429/auth errors are not retried, only connection errors with backoff.
- GPX/TCX are not supported (FIT only). Time zone: UTC.

## Best-effort calculation

See [docs/best-efforts.md](docs/best-efforts.md).

## Future extension: training plans

Not part of this version (no tables, no endpoints). The plan is a separate domain module (`backend/app/training_plans/`)
with its own API (`/api/v1/training-plans`) and its own data model, which accesses `activities` only via user ID and activity data (not via
Garmin logic) to enable planned-vs-actual comparisons. Open decisions:

- **File formats:** e.g. CSV, JSON, ICS, Garmin workout format/FIT workout – open.
- **Validation:** schema, size/row limits, units (pace/distance/heart rate), error handling – open.
- **Storage:** original file vs. normalized model, versioning, deletion concept – open.
- **Plan views:** calendar/week view, planned-vs-actual comparison with activities, matching rules – open.

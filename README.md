# Laufbestzeiten (vfl-trainings)

Mehrbenutzer-Webanwendung, die aus Garmin-Connect-Aktivitäten (inoffizielle Anbindung über
[`garminconnect`](https://github.com/cyberjunky/python-garminconnect) 0.3.21) oder importierten FIT-Dateien die schnellsten
zusammenhängenden Abschnitte über 1, 5, 10 und 20 km ermittelt (Standard: letzte 365 Tage, alternativ letztes Kalenderjahr).

**Stack:** FastAPI · SQLAlchemy 2 · Alembic · PostgreSQL · Celery/Redis · React/TypeScript/Vite · pytest · Vitest.

## Struktur

```
backend/app/
  api/         HTTP (FastAPI, Schemas, Auth-/CSRF-Dependencies)
  services/    Geschäftslogik (Auth, Verbindungen, Import, Jobs, Abfragen)
  db/          Modelle und Sessions       security/  Argon2id, AES-GCM, Rate Limits
  analysis/    Bestzeit-Algorithmus (ohne Garmin-Bezug)   fit/  FIT-Parser
  providers/   Provider-Schnittstelle + Garmin-Adapter (einzige Stelle mit Bibliotheksbezug)
  worker/      Celery-Tasks
backend/alembic/   Migrationen        frontend/   React-App        docs/best-efforts.md
```

## Lokaler Start (Docker Compose)

```bash
cp .env.example .env
# POSTGRES_PASSWORD setzen und Schlüssel erzeugen:
docker compose build backend
docker compose run --rm --no-deps -e TOKEN_ENCRYPTION_KEY=x backend \
  python -c "from app.security.crypto import generate_key; print(generate_key())"
# Ausgabe als TOKEN_ENCRYPTION_KEY in .env eintragen
docker compose up --build
```

Oberfläche: http://localhost:5173 · API: http://localhost:8000/api/v1 (OpenAPI unter `/docs`, nur außerhalb von Produktion).

## Tests und Linting

```bash
cd backend && pip install -e ".[dev]" && pytest && ruff check . && ruff format --check . && mypy app
cd frontend && npm install && npm run typecheck && npm test && npm run build
```

Backend-Tests laufen ohne Garmin-Zugang (Mock-Provider) auf SQLite; die Migration wurde zusätzlich gegen PostgreSQL 16 geprüft
(`alembic upgrade head`, `alembic check`).

## Konfiguration (Umgebungsvariablen)

| Variable | Bedeutung |
|---|---|
| `APP_ENV` | `development` / `production`. In Produktion sind Schlüssel und `COOKIE_SECURE=true` Pflicht, Docs aus |
| `DATABASE_URL`, `REDIS_URL` | Verbindungen |
| `TOKEN_ENCRYPTION_KEY` | AES-256-GCM-Schlüssel (außerhalb der DB); mehrere kommagetrennt zur Rotation (erster verschlüsselt) |
| `COOKIE_SECURE`, `COOKIE_SAMESITE` | Cookie-Flags (`lax`/`strict`) |
| `ALLOWED_ORIGINS` | Erlaubte Origins für schreibende Requests |
| `MAX_FIT_UPLOAD_BYTES` | Upload-Limit (Standard 10 MiB) |
| `SYNC_MAX_NEW_ACTIVITIES`, `SYNC_REQUEST_DELAY_SECONDS`, `PROVIDER_RETRY_*` | Sync-Begrenzung, Abstand, Backoff |
| `RATE_LIMIT_ENABLED` | Rate Limits an/aus |

## API (`/api/v1`)

Cookie-Sitzung (`HttpOnly`); schreibende Requests benötigen `X-CSRF-Token` (aus `GET /auth/session` bzw. Login).

| Endpunkt | Zweck |
|---|---|
| `POST /auth/register`, `/auth/login`, `/auth/logout`, `GET /auth/session` | Konto/Sitzung |
| `GET /garmin/status`, `POST /garmin/connect`, `POST /garmin/mfa`, `POST /garmin/sync`, `DELETE /garmin` | Garmin-Verbindung, Sync (Job), Trennen (löscht Tokens) |
| `POST /imports/fit` | FIT-Import (Job) |
| `GET /jobs`, `GET /jobs/{id}` | Jobstatus |
| `GET /best-efforts?period=last_365_days\|last_calendar_year` | Bestzeiten |
| `GET /activities`, `GET /activities/{id}` | Aktivitäten |
| `DELETE /account/data`, `DELETE /account` | Daten bzw. Konto löschen |
| `GET /health` | Health |

## Sicherheit

- Passwörter: Argon2id. Garmin-Passwörter werden nur für den Loginversuch im Speicher gehalten, nie gespeichert oder geloggt.
- Garmin-Tokens: AES-256-GCM (Nutzer-ID als AAD), Schlüssel aus der Umgebung; „Trennen" löscht sie.
- Sitzungen serverseitig, Cookie `HttpOnly`, `SameSite`, in Produktion `Secure`; CSRF-Token + Origin-Prüfung; Rate Limits auf Login, Registrierung, Garmin-Verbindung/MFA/Sync, Import und Löschung.
- Jede Abfrage ist auf `user_id` eingeschränkt (Tests in `backend/tests/test_tenancy.py`); fremde IDs liefern 404.
- Logs/Fehlermeldungen werden redigiert; Bibliotheksfehler werden nur in feste Statuscodes übersetzt.
- Betriebsgrenzen: Hinter einem Reverse Proxy mit HTTPS betreiben. Ohne Redis ist der Rate Limiter prozesslokal. Es gibt keine E-Mail-Verifizierung und kein Passwort-Reset.

## Bekannte Einschränkungen der inoffiziellen Garmin-Anbindung

- Kein offizielles Garmin-API; die Bibliothek kann jederzeit durch Garmin-Änderungen, Cloudflare, CAPTCHA oder Rate Limits (HTTP 429) ausfallen. Es gibt **keine Umgehung**; bei Fehlern erscheint eine Meldung, FIT-Import ist die Alternative.
- MFA wird nur über den Bibliotheksablauf unterstützt (Code wird beim Login von Garmin versendet, danach `POST /garmin/mfa`); ein separates „Challenge anfordern" existiert nicht.
- Kein belegter serverseitiger Token-Widerruf; „Trennen" löscht die Tokens nur lokal.
- Es werden nur Läufe geladen (max. 100 neue pro Job, mit Pausen); 429/Auth-Fehler werden nicht wiederholt, nur Verbindungsfehler mit Backoff.
- GPX/TCX werden nicht unterstützt (nur FIT). Zeitzonen: UTC.

## Bestzeitberechnung

Siehe [docs/best-efforts.md](docs/best-efforts.md).

## Spätere Erweiterung: Trainingspläne

Nicht Teil dieser Version (keine Tabellen, keine Endpunkte). Vorgesehen ist ein eigenes Fachmodul (`backend/app/training_plans/`)
mit eigener API (`/api/v1/training-plans`) und eigenem Datenmodell, das nur über Nutzer-ID und Aktivitätsdaten (nicht über
Garmin-Logik) auf `activities` zugreift, um Soll/Ist-Vergleiche zu ermöglichen. Offene Entscheidungen:

- **Dateiformate:** z. B. CSV, JSON, ICS, Garmin-Workout-Format/FIT-Workout – offen.
- **Validierung:** Schema, Größen-/Zeilenlimits, Einheiten (Pace/Distanz/Herzfrequenz), Umgang mit Fehlern – offen.
- **Speicherung:** Originaldatei vs. normalisiertes Modell, Versionierung, Löschkonzept – offen.
- **Plananzeigen:** Kalender-/Wochenansicht, Soll/Ist-Abgleich mit Aktivitäten, Zuordnungsregeln – offen.

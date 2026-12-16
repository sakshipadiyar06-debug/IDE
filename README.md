# Cloud Firmware Studio

A cloud-first embedded development workspace, designed around an authenticated web IDE and isolated backend builds. This repository starts with the architecture and Phase 1 backend foundation, following the staged delivery plan in the original project brief.

## What is implemented now

- Supabase Auth signup and password-token exchange endpoints.
- JWT validation using Supabase JWKS (or an explicitly configured legacy HS256 secret).
- PostgreSQL SQLAlchemy models for the complete initial domain schema.
- Authenticated, owner-scoped project create/list/read endpoints.
- Docker Compose development stack for PostgreSQL, Redis, and the API.
- Full architecture, database relationships, API plan, and phased delivery notes in [`docs/architecture.md`](docs/architecture.md).

The IDE UI, file-content object storage, asynchronous compiler workers, artifact downloads, browser extension, and flashing flow remain later phases; the design document states their intended boundaries and interfaces. No user source is executed by the API.

## Architecture at a glance

```mermaid
flowchart LR
  Browser[React + TypeScript IDE] -->|Supabase session / REST| API[FastAPI API]
  Extension[Chromium MV3 extension] -->|one-time session handoff / REST| API
  API --> DB[(PostgreSQL metadata)]
  API --> Store[(Private object storage)]
  API --> Queue[(Redis job queue)]
  Queue --> Worker[Build worker]
  Worker --> Sandbox[Ephemeral unprivileged toolchain container]
  Worker --> Store
  API --> Supabase[Supabase Auth]
  Browser -->|Web Serial after build| Device[Supported board]
```

## Run the Phase 1 API locally

Requirements: Docker Desktop with Compose and a Supabase project (Auth enabled).

1. Copy `.env.example` to `.env` and set `SUPABASE_URL` and `SUPABASE_ANON_KEY`.
2. Start the services with `docker compose up --build`.
3. Open the interactive API reference at [http://localhost:8000/docs](http://localhost:8000/docs).
4. Use `POST /api/v1/auth/signup`, then `POST /api/v1/auth/token` to obtain an access token. Send it as `Authorization: Bearer <access_token>` to the project endpoints.

Compose enables development-only schema creation. Production deployments must use reviewed database migrations, managed secrets, TLS, and private object storage. See the security and operations sections of the architecture document before deployment.

## API smoke-check

After creating an account and obtaining a token in `/docs`, create a project with:

```json
{
  "name": "ESP32 sensor",
  "description": "Temperature sensor firmware"
}
```

Then call `GET /api/v1/projects` with the same bearer token. Project records are scoped to the authenticated Supabase subject. Another account receives only its own projects.

## Delivery status

| Phase | Scope | Status |
| --- | --- | --- |
| 1 | Backend foundation, schema, Supabase authentication | Implemented as starter foundation |
| 2 | Multi-user project management | Basic create/list/read API implemented |
| 3 | Hierarchical file API, object storage, autosave, version snapshots | Designed |
| 4 | SDK and board registry | Schema designed |
| 5 | Isolated PlatformIO build engine | Designed; not enabled |
| 6 | Redis worker queue, artifacts, live status | Designed |
| 7 | React IDE and Chromium extension SSO | Designed |
| 8 | Firmware flashing | Designed as browser-side Web Serial / optional local agent |
| 9 | Production hardening, migration workflow, deployment | Planned |

See [`docs/architecture.md`](docs/architecture.md) for the complete system design, entity relationships, API catalogue, and implementation sequence.

# Cloud Firmware Studio

A cloud-first embedded development workspace, designed around an authenticated web IDE and isolated backend builds. This repository starts with the architecture and Phase 1 backend foundation, following the staged delivery plan in the original project brief.

## What is implemented now

- Supabase Auth signup and password-token exchange endpoints.
- JWT validation using Supabase JWKS (or an explicitly configured legacy HS256 secret).
- PostgreSQL SQLAlchemy models for the complete initial domain schema.
- Authenticated, owner-scoped project create/list/read endpoints.
- Docker Compose development stack for PostgreSQL, Redis, and the API.
- React + TypeScript + Monaco IDE preview in the requested dark developer palette.
- Adapter plan interfaces for Arduino CLI, PlatformIO, ESP-IDF, STM32, MicroPython, and Pico.
- Full architecture, database comparison, cross-browser plan, AWS deployment stages, pricing assumptions, and service limits in [`docs/architecture.md`](docs/architecture.md) and [`docs/deployment.md`](docs/deployment.md).

The IDE currently uses preview project data and is not connected to the API. It is designed to remain the primary app and work without a browser extension. Chrome, Edge, and Firefox extension packaging, Cognito, API Gateway/Lambda deployment, S3 project storage, asynchronous EC2 Docker build workers, artifact downloads, and the flashing flow remain later phases. Adapter code creates fixed-argument build plans; it does not execute user code. No user source is executed by the API, and no AWS infrastructure has been provisioned.

## Architecture at a glance

```mermaid
flowchart LR
  Browser[Browser IDE, extension optional] --> Cognito[Amazon Cognito]
  Browser --> Gateway[API Gateway HTTP API]
  Extension[WebExtensions: Chrome / Edge / Firefox] -->|one-time code| Gateway
  Gateway --> API[FastAPI on Lambda, lightweight operations]
  API --> DB[(PostgreSQL via Supabase, initial metadata)]
  API --> Store[(Private S3 source and artifacts)]
  API --> Queue[SQS build queue]
  Queue --> EC2[On-demand EC2 Docker build worker]
  EC2 --> ECR[ECR pinned toolchain images]
  EC2 --> Store
  API --> CW[CloudWatch]
  EC2 --> CW
  Browser -->|download then flash locally| Device[Board or optional flashing agent]
```

## Run locally

Requirements: Docker Desktop with Compose, a Supabase project (Auth enabled for the current local prototype), and Node.js 20.19+ or 22.12+ for the Vite frontend. AWS services are not required to run the local starter.

1. Copy `.env.example` to `.env` and set your Supabase project URL and publishable key. To persist metadata in the hosted database, add the Supabase Session Pooler URI to `SUPABASE_DATABASE_URL`; keep its password only in the ignored local `.env`. If that field is blank, Compose uses local PostgreSQL.
2. Start PostgreSQL, Redis, and the API with `docker compose up --build`.
3. In a second terminal, run `cd frontend`, `npm install`, and `npm run dev`.
4. Open the dark IDE preview at [http://localhost:5173](http://localhost:5173) and the API reference at [http://localhost:8000/docs](http://localhost:8000/docs).
5. Use `POST /api/v1/auth/signup`, then `POST /api/v1/auth/token` to obtain an access token. Send it as `Authorization: Bearer <access_token>` to the project endpoints.

Compose enables development-only schema creation. Production deployments must use reviewed database migrations, managed secrets, TLS, and private object storage. The AWS rollout, cross-browser packaging, database comparison, cost assumptions, free tier limitations, and pre-deployment budget checks are documented in [`docs/deployment.md`](docs/deployment.md). Do not assume any AWS service is permanently free; no paid cloud resources are activated by this repository.

## API smoke-check

After creating an account and obtaining a token in `/docs`, create a project with:

```json
{
  "name": "ESP32 sensor",
  "description": "Temperature sensor firmware"
}
```

Then call `GET /api/v1/projects` with the same bearer token. Project records are scoped to the authenticated identity subject (Supabase Auth in the current local starter; Cognito is the cloud target). Another account receives only its own projects.

## Delivery status

| Phase | Scope | Status |
| --- | --- | --- |
| 1 | Backend foundation, schema, Supabase authentication | Implemented as starter foundation |
| 2 | Multi-user project management | Basic create/list/read API implemented |
| 3 | Hierarchical file API, object storage, autosave, version snapshots | Designed |
| 4 | SDK and board registry | Schema includes build profiles and board compatibility |
| 5 | Isolated multi-environment build engine | Adapter plan interfaces implemented; worker execution not enabled |
| 6 | Redis worker queue, artifacts, live status | Designed |
| 7 | React IDE and cross-browser extensions | Dark IDE preview implemented; project APIs, Chrome/Edge/Firefox packages, and one-time SSO remain |
| 8 | Firmware flashing | Designed as browser-side Web Serial / optional local agent |
| 9 | AWS rollout, production hardening, migration workflow, deployment | Architecture and cost plan documented; cloud resources and deployment are not provisioned |

See [`docs/architecture.md`](docs/architecture.md) for the complete system design, entity relationships, API catalogue, and implementation sequence.

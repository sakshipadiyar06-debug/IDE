# Cloud Firmware Studio

Cloud Firmware Studio is a browser IDE foundation for embedded firmware projects. It keeps the VS Code inspired dark IDE and now connects project files and edits to the authenticated backend.

## Current implementation

- Supabase email and password sign-up, sign-in, refresh, and sign-out through the FastAPI backend.
- Short-lived access and refresh tokens are kept in `HttpOnly` cookies; production cookies use the `Secure` flag.
- JWT verification uses the configured Supabase signing key or project JWKS.
- PostgreSQL SQLAlchemy schema for users, projects, files, boards, SDK versions, dependencies, build jobs, artifacts, and project snapshots.
- Owner-scoped project APIs support create, list, rename, duplicate, delete, and file/folder management. Duplicate copies source, dependencies, and the saved build profile without copying build history or artifacts.
- React dashboard connected to authenticated project APIs, including search, environment filtering, project lifecycle actions, and creation from blank or environment-specific Arduino, PlatformIO, ESP-IDF, STM32, MicroPython, and Pico starter files.
- Monaco opens each project's actual UTF-8 files. File and folder create, rename, and delete operations are persisted through FastAPI.
- Editor changes autosave after a short pause. SHA-256 revision checks prevent a stale editor from silently replacing a newer saved revision.
- Project files, source snapshots, logs, and artifacts use a storage adapter: a persistent Docker volume by default, private Supabase Storage when configured, or private AWS S3 when configured.
- Seeded board and SDK registry covers Arduino, PlatformIO, ESP-IDF, STM32, MicroPython, and Raspberry Pi Pico, with explicit board compatibility.
- Each project can save a compatible board, SDK version, and build profile. The backend resolves that saved registry mapping into the appropriate compiler adapter configuration.
- Authenticated build submission snapshots project source and creates a queued build record. The API exposes per-project history, bounded logs, status polling, and owner-checked artifact downloads.
- Build output shows job IDs, board and SDK versions, queue/start/finish timestamps, compiler warning/error lines, artifact checksums, sizes, and download actions when the worker has completed.
- Cloud worker code polls PostgreSQL, runs compiler commands in per-job network-disabled containers, and stores logs/artifacts through the configured private storage adapter.
- Architecture, database choice, browser compatibility, AWS deployment, and free-tier limits documented in [`docs/architecture.md`](docs/architecture.md) and [`docs/deployment.md`](docs/deployment.md).

The starter SDK records have no approved Docker image digests, so build submission is deliberately blocked until reviewed toolchain images are registered and cached on a worker. Build logs are saved when a job finishes; status is polled by the IDE. No AWS resources have been provisioned, and hardware flashing is not implemented.

## Architecture

```mermaid
flowchart LR
  Browser[React + Monaco IDE] -->|HttpOnly session and file APIs| API[FastAPI]
  API --> Auth[Supabase Auth]
  API --> DB[(PostgreSQL metadata)]
  API --> Files[(Local volume, private Supabase Storage, or private S3)]
  API --> Jobs[(PostgreSQL build jobs)]
  Worker -->|polls queued jobs| Jobs
  Worker -->|separate per-job containers| Docker[Cloud Docker Engine]
  Worker --> Files
  API -. future queue dispatch .-> Queue[SQS]
  Queue -. future hosted worker path .-> Worker
  Browser -. later: explicit USB permission .-> Board[Connected board]
```

The detailed service boundaries, folder structure, relational schema, compile flow, Flash & Run flow, board and SDK strategy, browser support, installation tools, and roadmap are in [`docs/architecture.md`](docs/architecture.md).

## Run locally

Requirements: Docker Desktop with Compose, Node.js 20.19+ or 22.12+, npm, and a Supabase project with email/password Auth enabled.

1. Copy `.env.example` to `.env`.
2. Set `SUPABASE_URL` and `SUPABASE_ANON_KEY` from the Supabase project API settings. To store project metadata in hosted PostgreSQL, set `SUPABASE_DATABASE_URL` to the Session Pooler URI with the SQLAlchemy `postgresql+psycopg` driver and `sslmode=require`. Keep the database password only in the ignored local `.env`.
3. Keep `STORAGE_BACKEND=local` for free local development; Compose stores project source in its persistent `projectfiles` volume. To use Supabase Storage, create a **private** bucket (default name `project-files`), set `STORAGE_BACKEND=supabase`, and set `SUPABASE_SERVICE_ROLE_KEY` in `.env`. For AWS, create a private S3 bucket and set `STORAGE_BACKEND=s3`, `S3_BUCKET`, and `AWS_REGION`; prefer an EC2 IAM role for credentials. S3 requests may incur charges. Never put storage credentials in frontend variables or commit them.
4. Start the local API, PostgreSQL, and Redis containers:

   ```powershell
   docker compose up --build
   ```

5. In a second PowerShell window, start the website:

   ```powershell
   Set-Location frontend
   npm install
   npm run dev
   ```

6. Open [http://localhost:5173](http://localhost:5173), create or sign in to your account, create a project, then add source or configuration files from Explorer. The API reference is at [http://localhost:8000/docs](http://localhost:8000/docs).

The worker is intended to run on a cloud worker host with Docker installed; it is intentionally not part of local Compose so firmware does not compile on your computer. The seeded SDK registry has no pinned images yet, and no cloud worker is provisioned, so build submission remains blocked until reviewed digest-pinned compiler images and cloud infrastructure are ready.

Vite proxies `/api` to the local FastAPI service. Compose creates the local development schema; production needs reviewed migrations, TLS, managed secrets, and private object storage. AWS is not required for local development.

## API outline

- `POST /api/v1/auth/signup`
- `POST /api/v1/auth/token`
- `POST /api/v1/auth/refresh`
- `POST /api/v1/auth/logout`
- `GET /api/v1/auth/me`
- `POST /api/v1/projects`
- `GET /api/v1/projects`
- `GET /api/v1/projects/{project_id}`
- `PUT /api/v1/projects/{project_id}`
- `POST /api/v1/projects/{project_id}/duplicate`
- `DELETE /api/v1/projects/{project_id}`
- `GET /api/v1/projects/{project_id}/files`
- `POST /api/v1/projects/{project_id}/files`
- `GET`, `PUT`, `PATCH`, `DELETE /api/v1/projects/{project_id}/files/{file_id}`
- `GET /api/v1/boards?environment=...`, `GET /api/v1/boards/{board_id}`
- `GET /api/v1/sdks?environment=...&board_id=...`, `GET /api/v1/sdks/{sdk_id}`
- `GET`, `PUT /api/v1/projects/{project_id}/sdk`
- `POST`, `GET /api/v1/projects/{project_id}/builds`
- `GET /api/v1/builds/{build_id}`
- `POST /api/v1/builds/{build_id}/cancel`
- `GET /api/v1/builds/{build_id}/logs`
- `GET /api/v1/builds/{build_id}/flash-manifest`
- `GET /api/v1/artifacts/{artifact_id}/download`

The website uses cookie sessions. Swagger and other API clients can also use a bearer token. Project ownership comes from the verified token subject, never from a user ID sent by the browser. A second account cannot read the first account's project.

File contents are UTF-8 text and default to a 1 MiB per-file limit; projects are limited to 2,000 file and folder records by default. Adjust `MAX_PROJECT_FILE_BYTES` and `MAX_PROJECT_FILES` in `.env` for local deployments. Each write stores an immutable object revision and updates metadata only when the `If-Match` SHA-256 revision is current.

Build snapshots default to 20 MiB total, artifacts to 50 MiB each, and compile time to 10 minutes. The worker keeps a bounded 1 MiB log tail and removes per-job containers and volumes at completion. Its temporary Docker volume has no disk quota; configure host-level disk limits before compiling untrusted projects outside local development.

## Delivery status

| Phase | Scope | Status |
| --- | --- | --- |
| 1 | React/FastAPI foundation, PostgreSQL metadata, Supabase Auth, dashboard, project creation | Implemented locally |
| 2 | Hierarchical project files, Monaco file operations, autosave, revision checks | Implemented locally; local volume, Supabase Storage, or S3 adapter |
| 3 | SDK/board registry and project build profiles | Catalog, compatibility APIs, project selection, and adapter resolution implemented locally |
| 4 | Isolated Docker builds, job queue, logs, artifacts | Build API and cloud worker code implemented; no cloud worker or trusted image digests are provisioned |
| 5 | Browser compatibility layer, Web Serial Monitor, SHA-256-verified flash manifest workflow | Implemented; wire-protocol flash drivers (e.g. `esptool-js`) remain optional/staged |
| 6 | AWS deployment, monitoring, cost controls, browser compatibility release | Architecture documented; resources not provisioned |

The dark IDE workspace is retained and edits now persist through the file API. Board and SDK choices persist with each project. Build history, status, compiler logs, and artifact download views use the backend APIs. The catalog has no pinned container image digests, so no firmware compilation can run yet. No device access is attempted.

# Cloud Firmware Studio

Cloud Firmware Studio is a browser IDE foundation for embedded firmware projects. It keeps the VS Code inspired dark IDE and now connects project files and edits to the authenticated backend.

## Current implementation

- Supabase email and password sign-up, sign-in, refresh, and sign-out through the FastAPI backend.
- Short-lived access and refresh tokens are kept in `HttpOnly` cookies; production cookies use the `Secure` flag.
- JWT verification uses the configured Supabase signing key or project JWKS.
- PostgreSQL SQLAlchemy schema for users, projects, files, boards, SDK versions, dependencies, build jobs, artifacts, and project snapshots.
- Owner-scoped API endpoints for creating and listing projects, reading project details, and managing project files and folders.
- React dashboard connected to authenticated project APIs, including search, environment filtering, and project creation.
- Monaco opens each project's actual UTF-8 files. File and folder create, rename, and delete operations are persisted through FastAPI.
- Editor changes autosave after a short pause. SHA-256 revision checks prevent a stale editor from silently replacing a newer saved revision.
- Project file bytes use a storage adapter: a persistent Docker volume by default, or a private Supabase Storage bucket when explicitly configured.
- Modular adapter plans for Arduino CLI, PlatformIO, ESP-IDF, STM32, MicroPython, and RP2040.
- Architecture, database choice, browser compatibility, AWS deployment, and free-tier limits documented in [`docs/architecture.md`](docs/architecture.md) and [`docs/deployment.md`](docs/deployment.md).

Cloud compilation workers, build history, artifact downloads, live build updates, and USB flashing are not implemented yet. The interface does not claim builds or flashes succeeded. No AWS resources have been provisioned.

## Architecture

```mermaid
flowchart LR
  Browser[React + Monaco IDE] -->|HttpOnly session and file APIs| API[FastAPI]
  API --> Auth[Supabase Auth]
  API --> DB[(PostgreSQL metadata)]
  API --> Files[(Local Docker volume or private Supabase Storage)]
  API -. later: build job .-> Queue[SQS / job queue]
  Queue -. later .-> Worker[EC2 Docker build worker]
  Worker -. source and artifacts .-> S3[(Private S3)]
  Browser -. later: explicit USB permission .-> Board[Connected board]
```

The detailed service boundaries, folder structure, relational schema, compile flow, Flash & Run flow, board and SDK strategy, browser support, installation tools, and roadmap are in [`docs/architecture.md`](docs/architecture.md).

## Run locally

Requirements: Docker Desktop with Compose, Node.js 20.19+ or 22.12+, npm, and a Supabase project with email/password Auth enabled.

1. Copy `.env.example` to `.env`.
2. Set `SUPABASE_URL` and `SUPABASE_ANON_KEY` from the Supabase project API settings. To store project metadata in hosted PostgreSQL, set `SUPABASE_DATABASE_URL` to the Session Pooler URI with the SQLAlchemy `postgresql+psycopg` driver and `sslmode=require`. Keep the database password only in the ignored local `.env`.
3. Keep `STORAGE_BACKEND=local` for free local development; Compose stores project source in its persistent `projectfiles` volume. To use Supabase Storage, create a **private** bucket (default name `project-files`), set `STORAGE_BACKEND=supabase`, and set `SUPABASE_SERVICE_ROLE_KEY` in `.env`. Never put that service role key in frontend variables or commit it.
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
- `GET /api/v1/projects/{project_id}/files`
- `POST /api/v1/projects/{project_id}/files`
- `GET`, `PUT`, `PATCH`, `DELETE /api/v1/projects/{project_id}/files/{file_id}`

The website uses cookie sessions. Swagger and other API clients can also use a bearer token. Project ownership comes from the verified token subject, never from a user ID sent by the browser. A second account cannot read the first account's project.

File contents are UTF-8 text and default to a 1 MiB per-file limit; projects are limited to 2,000 file and folder records by default. Adjust `MAX_PROJECT_FILE_BYTES` and `MAX_PROJECT_FILES` in `.env` for local deployments. Each write stores an immutable object revision and updates metadata only when the `If-Match` SHA-256 revision is current.

## Delivery status

| Phase | Scope | Status |
| --- | --- | --- |
| 1 | React/FastAPI foundation, PostgreSQL metadata, Supabase Auth, dashboard, project creation | Implemented locally |
| 2 | Hierarchical project files, Monaco file operations, autosave, revision checks | Implemented locally; local volume or Supabase Storage adapter |
| 3 | SDK/board registry and project build profiles | Schema and adapter contracts started |
| 4 | Isolated Docker cloud builds, job queue, logs, artifacts | Planned; no builds are executed yet |
| 5 | Web Serial/WebUSB, board-specific flashing, serial monitor | Planned; no device access is attempted yet |
| 6 | AWS deployment, monitoring, cost controls, browser compatibility release | Architecture documented; resources not provisioned |

The dark IDE workspace is retained and edits now persist through the file API. Build, artifact, and hardware panels remain staged features; source files are not compiled and no device access is attempted.

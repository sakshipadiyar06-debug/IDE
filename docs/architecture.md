# System architecture and implementation plan

## 1. Product boundary

Cloud Firmware Studio keeps source editing, project metadata, authentication, build scheduling, logs, and artifact storage in cloud services. Compilation runs in a dedicated worker and an ephemeral, unprivileged container. The FastAPI request process never executes user code. Flashing is a separate client-side capability: the cloud produces a signed/downloadable artifact, then the browser uses Web Serial/WebUSB where supported or delegates to an explicitly installed local agent.

The website is the complete product and remains usable when no extension is installed. The extension is a convenience access layer, not a second IDE or identity system. The shared WebExtensions codebase targets Chrome, Edge, and Firefox for the initial release; Safari is a later compatibility target, not a release blocker. Use browser-compatible extension APIs (with `webextension-polyfill` where useful), keep browser-specific manifests/build settings separate, and never let browser-specific APIs leak into the web IDE.

The extension uses the same Cognito identity and API as the website. It must never read website local storage or copy long-lived bearer tokens from page scripts. The SSO handoff uses a short-lived, single-use code issued by the website backend and exchanged by the extension over HTTPS. Both clients address the same owner-scoped cloud projects and files.

## 2. Logical architecture

```mermaid
flowchart TB
  subgraph Clients
    IDE[Browser IDE: React + TypeScript + Monaco]
    EXT[Shared WebExtensions: Chrome / Edge / Firefox]
    HW[Local board via browser APIs or flashing agent]
  end
  AUTH[Amazon Cognito]
  GW[Amazon API Gateway HTTP API]
  API[FastAPI on AWS Lambda\nlightweight API only]
  PG[(PostgreSQL via Supabase\ninitial relational metadata)]
  S3[(Private Amazon S3\nsource objects + logs + artifacts)]
  Q[(Amazon SQS build queue)]
  EC2[On-demand EC2 Docker workers]
  ECR[Amazon ECR pinned toolchain images]
  CW[Amazon CloudWatch]
  IDE --> AUTH
  IDE --> GW
  EXT -->|single-use SSO exchange| GW
  EXT --> IDE
  GW --> API
  API --> PG
  API --> S3
  API --> Q --> EC2
  EC2 --> ECR
  EC2 --> S3
  API --> CW
  EC2 --> CW
  IDE -->|download artifact and flash locally| HW
```

### IDE visual system

The primary workspace is a full-screen developer tool, not an administrative dashboard. Keep the main canvas and editor at `#0D1117`, the file explorer and activity rail at `#161B22`, panels at `#1C2128`, separators at `#30363D`, main text at `#E6EDF3`, muted text at `#8B949E`, focus/actions at `#58A6FF`, success at `#3FB950`, and errors at `#F85149`. The editor area is the dominant surface. The explorer, tab strip, integrated terminal/build output, SDK/board inspector, and build/artifact history use restrained borders and compact developer-oriented controls.

The IDE includes a project switcher/dashboard, hierarchical explorer, multi-file tabs, Monaco syntax highlighting, autosave state, environment/board/SDK selectors, build controls, terminal/output panels, problem counts, recent build history, and artifact download actions. Build output is tied to a durable build ID and selected toolchain profile. The terminal displays build logs only; it is not a general shell on the server.

### Service responsibilities

- **Amazon Cognito:** target registration, login, recovery, identity subject, and signed access tokens. FastAPI verifies issuer, audience, expiry, and signature; passwords never enter project services.
- **API Gateway + FastAPI on Lambda:** API Gateway handles HTTPS routing and Cognito JWT authorization; Lambda runs short API operations through an ASGI adapter such as Mangum. Lambda validates/build-submits and reads job status; it never performs a firmware compile.
- **PostgreSQL through Supabase (initial metadata choice):** relational users, projects, file manifests, boards/SDKs, dependencies, jobs, artifacts, and version manifests. Cognito `sub` is the stable owner ID. Keep database access behind a repository layer so DynamoDB remains a viable AWS-native option.
- **Amazon S3:** private source snapshots, large build logs, and generated `.bin`, `.hex`, `.elf`, `.uf2`, and `.mpy` artifacts. Keep objects out of metadata rows, use opaque server-generated keys, version or snapshot sources, and issue short-lived signed URLs after ownership checks.
- **Amazon SQS:** durable build dispatch with visibility timeout, retry/DLQ policy, and job ID. PostgreSQL remains the initial source of truth for job state; SQS is delivery, not the build-history database.
- **EC2 Docker workers + ECR:** worker instances poll the queue only when active; each job runs in a restricted container from a pinned ECR image. Worker startup/stop is event- or schedule-driven and must drain jobs safely. Persistent toolchain caches are reusable, while per-job source/build scratch is temporary.
- **Amazon CloudWatch:** structured API/worker logs, metrics, alarms, and build diagnostics. Set explicit retention so log volume does not grow indefinitely.
- **Build runner:** a fresh or safely recycled container per build. Run as non-root, read-only base filesystem, bounded writable workspace, no Docker socket, dropped capabilities, seccomp profile, CPU/memory/PID limits, timeout, and no outbound network by default. Toolchains are pinned and cached in trusted images, never installed from untrusted project scripts at runtime.
- **Compiler manager:** selects an adapter from the project's saved environment and pinned SDK/profile mapping. Each adapter validates its expected files, resolves only approved pinned dependencies, prepares the environment, returns a fixed command plan, gathers the adapter's artifacts, and exposes normalized logs. The manager never shells out in the API process.
- **React IDE:** Monaco editor, project tree, tabs, autosave with debounce and optimistic revision checks, SDK/board selection, build console, and artifact download.
- **Extension:** opens the website, lists recent projects, and uses a one-time session handoff. It cannot compile or access board hardware directly. The site itself has no extension dependency.
- **Flashing:** browser-side after an explicit user gesture and device permission. The API does not claim a cloud server can directly access a USB device attached to a user's computer.

## 3. Database schema and relationships

The ORM models in `backend/app/models/entities.py` define all ten initial domain tables. UUIDs are used for externally visible identifiers. Timestamps are UTC. PostgreSQL is the deployment database; JSON is used only for small structured configuration and version manifests, never for storing all source code.

| Table | Important fields and constraints | Relationships |
| --- | --- | --- |
| `users` | `id` equals the verified Supabase `sub`; email is nullable/cacheable; created/updated timestamps | One user owns many projects |
| `projects` | UUID, owner, name, description, environment, language, target board, created/updated timestamps; environment constraint and owner/updated index | Many files, versions, builds, dependencies; optional board; SDK selections through mapping |
| `project_files` | UUID, project, parent folder, normalized relative path, name, directory flag, opaque object key, size, SHA-256, modified time; unique project/path | Tree via self-reference; file bytes stored outside PostgreSQL |
| `boards` | vendor, canonical key, display name, MCU, metadata, active flag; unique key | Many projects |
| `sdk_registry` | name, version, adapter/toolchain, framework, compiler version, pinned image, toolchain location, approved dependencies, build command metadata, artifact types, profile catalog; unique name/version/framework | Many project SDK mappings and board compatibility mappings |
| `sdk_board_compatibility` | SDK version and board composite key | Normalized many-to-many mapping of supported toolchains to boards |
| `project_sdk_mapping` | project, SDK, config, default-selection flag, selected timestamp; unique project/SDK and at most one default per project | Joins projects and SDK versions |
| `project_dependencies` | project, package name, pinned version, source, manifest metadata; unique project/package | Many dependencies per project |
| `build_jobs` | project, requester, status, toolchain snapshot, queue/task ID, timestamps, duration, bounded log reference, error summary | Project has many jobs; one job has many artifacts |
| `build_artifacts` | job, artifact name/type (`bin`, `hex`, `elf`, `uf2`, or `mpy`), object key, size, SHA-256, expiry/created time | Belongs to one build; owning project is derived through the build job |
| `project_versions` | project, creator, label, manifest object key/hash, created time | Immutable project snapshots; content remains in object storage |

`users` is an application projection of the Cognito identity, not a password table. In the current local prototype it is populated from Supabase Auth; the AWS deployment migration changes the identity provider to Cognito while retaining the stable `sub` ownership contract. The portable schema avoids relying on Supabase's private schema so local PostgreSQL works. Owner checks use the verified token subject, then `projects.owner_id`; IDs supplied by clients never grant access.

### Database choice

The implementation uses PostgreSQL for metadata and supports a local volume, Supabase Storage, or AWS S3 for object bytes. The normalized project/file tree, SDK-to-board compatibility, dependencies, build history, and artifact relationships are relational and benefit from constraints, joins, migrations, and local PostgreSQL parity. Supabase is an external managed database/auth provider with its own plan and limits; when AWS Cognito is integrated, use Cognito as the identity authority and PostgreSQL as the metadata store. If eliminating the external database is a stronger requirement, use DynamoDB with a documented single-table access-pattern design (owner-project list, project tree, SDK/board lookup, job timeline, artifact lookup) and conditional writes; do not translate the relational schema table-for-table.

File paths are normalized relative paths. The API rejects absolute paths, `..`, control characters, duplicate normalized paths, oversized uploads, and attempts to access a project not owned by the caller. Local development defaults to a persistent Docker volume; private Supabase Storage and private S3 adapters are optional backend configurations. The S3 adapter uses the AWS SDK credential chain and validates every object key against the project/object UUID format. The browser never receives object storage credentials. The API verifies ownership and SHA-256 before returning an artifact; any future presigned S3 URLs must be short-lived and scoped to one authorized object and operation.

### Environments and adapter contracts

Every project records an environment: `arduino`, `platformio`, `esp_idf`, `stm32`, `micropython`, or `pico`. The selected `sdk_registry` row pins the compatible SDK/toolchain release and profile. `sdk_board_compatibility` is checked before the job is queued. Adapter and runner selection is based on this registry data; user-uploaded configuration cannot name an arbitrary container image, host path, or executable.

| Environment | Required project structure/configuration | Toolchain entry point | Typical outputs / behavior |
| --- | --- | --- | --- |
| Arduino C/C++ | `.ino`, `.cpp`, `.h`; vetted board core and pinned Arduino libraries | Arduino CLI `compile` with a registry-selected FQBN and server build directory | `.bin`, `.hex`, `.elf` as supported by the board/core |
| PlatformIO | `platformio.ini`, `src/`, optional `include/`, `lib/`, `test/`, pinned libraries | PlatformIO Core `run` in the isolated project directory | `.bin`, `.hex`, `.elf` |
| ESP-IDF | `CMakeLists.txt`, `main/`, optional `sdkconfig`, `components/` and pinned managed dependencies | `idf.py build` in the pinned ESP-IDF image | `.bin`, `.elf` and bootloader/partition artifacts where appropriate |
| STM32 | C/C++ source/header files, startup assembly, linker script, CMSIS/HAL, CMake or Make manifest | ARM GNU toolchain with a registry-selected CMake/Make profile | `.elf`, `.hex`, `.bin`, optional map file |
| MicroPython | `main.py`, `boot.py`, Python modules, compatible board firmware and pinned library manifest | Optional `mpy-cross` adapter step; source deployment is a separate local-device operation | `.mpy` only when requested; otherwise source files are transferred to a connected board, not treated as firmware binaries |
| Raspberry Pi Pico / RP2040 | `CMakeLists.txt`, Pico SDK-compatible sources/configuration | CMake + pinned Pico SDK and ARM toolchain | `.uf2`, `.elf`, and optionally `.bin` |

All adapters implement the same boundary: `validate_project()`, `resolve_dependencies()`, `prepare_environment()`, `compile_project()`, `collect_artifacts()`, and `retrieve_build_logs()`. The worker invokes these methods inside a build-runner contract, not in the FastAPI process. `compile_project()` returns a `BuildPlan` composed of fixed argument arrays and server-owned paths; it never interpolates a user string into a shell command. `resolve_dependencies()` accepts only pinned registry/catalog entries and runs without network access in the final compile container. SDK/profile administrators publish signed or reviewed immutable registry entries and pinned image digests.

MicroPython is intentionally modeled as two distinct operations: optional bytecode generation in a backend runner, and file transfer to a board attached to the user's machine. The browser/local agent owns USB access after explicit device selection; no cloud worker can directly see that device.

### Source, configuration, toolchain, intermediates, artifacts

Keep these storage classes separate. User source and project configuration live under the project namespace; immutable build snapshots use version manifests. SDK images and package caches live in a trusted toolchain registry/cache. Object files and temporary build directories are per-job scratch and are deleted on every completion path. Final `.bin`, `.hex`, `.elf`, `.uf2`, optional `.mpy`, maps, and logs are stored under build/artifact keys. Compilation reads an immutable source snapshot and writes only to a fresh build output mount, so a build cannot overwrite editable project files.

### Build state machine

`queued -> running -> succeeded | failed | timed_out`. The API creates a queued row after validating a saved SDK/profile and pinned image digest. The separate worker claims the oldest queued row with PostgreSQL `FOR UPDATE SKIP LOCKED`, then records the terminal result. On startup, it marks jobs left running beyond the build timeout as timed out and removes matching orphaned Docker containers and volumes. User cancellation and event streaming are not implemented yet. Artifacts are immutable and owner-checked after successful finalization.

### Compile workflow

1. The browser sends a project ID using the authenticated web session. The API gets the owner ID from the verified session and loads the project using both its ID and owner ID.
2. The API validates the saved environment, board/SDK compatibility, project layout, and digest-pinned image. The starter registry has no image digests yet, so build submission currently returns `409` before creating a job.
3. For a ready profile, the API reads and verifies saved source revisions, creates an immutable ZIP snapshot in configured private object storage, and inserts a `queued` build row. The API process never runs a compiler.
4. A separate cloud worker polls PostgreSQL and claims a queued row. This starter uses database polling rather than Redis or SQS; the AWS-hosted queue migration remains planned.
5. The adapter plan uses fixed argument arrays and server-owned paths. The worker uses the exact image only if its SHA-256 digest is already cached; it does not download images in response to a user build.
6. Docker creates a per-job named volume and non-root container. The container has no network, a read-only root filesystem, dropped capabilities, `no-new-privileges`, a 2 GiB memory cap, two CPU cores, 256 PIDs, a 256 MiB `/tmp`, and a 10-minute wall-clock limit. Source snapshots are limited to 20 MiB, individual artifacts to 50 MiB, and the saved log tail to 1 MiB.
7. The worker stores the bounded log tail and artifact bytes in the configured private storage adapter, then commits status and checksums to PostgreSQL. The S3 adapter is available but AWS credentials, buckets, and worker infrastructure are not configured by the repository.
8. The IDE polls job status every two seconds. It loads saved logs after the worker finishes and requests an owner-authorized artifact download, which the API integrity-checks before streaming.
9. The worker removes per-job containers and volumes after completion or failure. Project files are never mounted directly and are not modified. Host-level disk quotas and EC2 deployment remain required before accepting untrusted builds.

### Flash & Run workflow

Compilation and flashing are separate operations. Compilation uses the saved target board/profile; USB access and flashing are not part of a cloud build.

1. The user selects a completed build and presses Flash & Run. The browser verifies the build succeeded and that its board/profile matches the current project selection.
2. The API returns a short-lived authorized download for the build's flashing manifest and required artifacts. The manifest carries checksums, protocol, address/offset, and board-specific reset requirements.
3. The browser downloads the artifacts to browser memory and checks hashes before requesting hardware access.
4. After an explicit user gesture, the browser requests a device through Web Serial or WebUSB. No device access occurs on page load or on the cloud backend.
5. A board-family flasher interprets the manifest. ESP32 manifests may include bootloader, partition table, and application images at distinct offsets; RP2040 may use a UF2 bootloader; STM32 and Arduino need their compatible bootloader/protocol profile.
6. The UI reports progress and a truthful result. It resets the board only when the selected protocol supports it.
7. The serial monitor is a separate session with explicit port selection, baud rate, start/stop, disconnect handling, and clear output.
8. MicroPython source transfer is its own operation for a board already running MicroPython. Optional `mpy-cross` bytecode creation and customized MicroPython firmware builds are separate build profiles.

The browser keeps the primary IDE usable when hardware APIs are missing. Chrome and Edge can use Web Serial on supported secure origins; Firefox's website, editor, project API, builds, and downloads remain available without native Web Serial. WebUSB support also depends on browser, operating system, and board. Safari is a later target. Where direct flashing is unsupported, an optional local flashing agent can provide a documented fallback; it is not required for website use.

### Required development tools and local installation

For local IDE and API development, install:

- [Docker Desktop for Windows](https://docs.docker.com/desktop/setup/install/windows-install/) with Docker Compose. Compose runs the API, local PostgreSQL, and reserved Redis service; compiler SDKs are not installed on the development machine.
- [Node.js LTS](https://nodejs.org/en/download/) with npm to run the React/Vite site. From the `frontend` directory run `npm install`, then `npm run dev`.
- A Supabase project with email/password Auth enabled. Copy the project URL and publishable key into the root `.env` copied from `.env.example`. If using Supabase-hosted PostgreSQL instead of the local Compose database, add its Session Pooler URI to `SUPABASE_DATABASE_URL` in that ignored file. For cloud project-file storage, create a private bucket and configure the backend-only service role key; otherwise the local Compose volume is used.

Start the local API/database from the project root with `docker compose up --build`. In a second PowerShell terminal run `Set-Location frontend`, `npm install`, and `npm run dev`. Open `http://localhost:5173`; FastAPI Swagger is at `http://localhost:8000/docs`. Python 3.12 is needed only when running FastAPI outside Docker. A separate cloud worker host runs the worker process and its Docker Engine; the local IDE/API Compose stack does not compile firmware.

## 4. API surface

All routes are versioned under `/api/v1`. Endpoints marked **implemented** exist in the starter API. The others are design contracts for later phases.

| Method | Route | Auth | Purpose |
| --- | --- | --- | --- |
| `POST` | `/auth/signup` | Public | Forward signup; set session cookies when confirmation settings return a session (**implemented**) |
| `POST` | `/auth/token` | Public | Exchange password for an HttpOnly cookie session (**implemented**) |
| `POST` | `/auth/refresh`, `/auth/logout` | Refresh cookie / session cookie | Rotate or revoke the browser session (**implemented**) |
| `GET` | `/auth/me` | Cookie or bearer | Return the verified user subject/email (**implemented**) |
| `GET/POST` | `/projects` | Cookie or bearer | List/create caller-owned projects (**implemented**) |
| `GET/PUT/DELETE` | `/projects/{project_id}` | Cookie or bearer | Read, rename/update description, or delete a caller-owned project (**implemented**) |
| `POST` | `/projects/{project_id}/duplicate` | Cookie or bearer | Copy source files, dependencies, and saved profile without build history (**implemented**) |
| `GET/POST` | `/projects/{project_id}/files` | Cookie or bearer | List files/create file or folder; implemented |
| `GET/PUT/PATCH/DELETE` | `/projects/{project_id}/files/{file_id}` | Cookie or bearer | Read, autosave with `If-Match` SHA-256 revision, rename, or delete file/folder; implemented |
| `POST/GET` | `/projects/{project_id}/versions` | Bearer | Create/list immutable snapshots |
| `GET` | `/boards?environment=...`, `/sdks?environment=...&board_id=...` | Cookie or bearer | List active boards/SDK versions and filter by registered compatibility; implemented |
| `GET/PUT` | `/projects/{project_id}/sdk` | Cookie or bearer | Read/save a caller-owned project's compatible board, SDK version, and named profile; implemented |
| `GET/POST/DELETE` | `/projects/{project_id}/dependencies` | Bearer | Manage pinned dependencies |
| `POST/GET` | `/projects/{project_id}/builds` | Cookie or bearer | Snapshot source, enqueue, and list owner-scoped jobs; implemented |
| `GET` | `/builds/{build_id}`, `/builds/{build_id}/logs` | Cookie or bearer | Return job status and bounded saved logs; implemented |
| `GET` | `/artifacts/{artifact_id}/download` | Cookie or bearer | Check owner and SHA-256, then stream artifact; implemented |
| `GET` | `/builds/{build_id}/events` | Bearer | WebSocket or SSE status/log stream; planned, the IDE currently polls status |
| `POST` | `/extension/session/exchange` | One-time code | Redeem website-issued extension SSO code |
| `POST` | `/projects/{project_id}/flash-sessions` | Bearer | Optional audit record; device flashing remains local |
| `GET` | `/health/live`, `/health/ready` | Public/internal | Liveness and dependency readiness |

Project-scoped routes first query by both `project_id` and authenticated `owner_id`. A missing or foreign project returns the same `404` to avoid disclosing project existence. Rate limits apply to authentication, uploads, and build submission.

## 5. Backend folder structure

```text
backend/
  app/
    main.py                 FastAPI app and health endpoints
    config.py               typed environment configuration
    database.py             SQLAlchemy engine/session
    api/
      dependencies.py       cookie/bearer principal and DB session dependencies
      router.py             API version router
      routes/               auth and project endpoints
    models/                 normalized SQLAlchemy entities
    schemas/                request/response validation
    services/               Supabase Auth, catalog seeding, and saved profile resolution
    compiler/               fixed-argument adapter plans for six environments
    storage/                local-volume, Supabase Storage, and S3 adapters
    workers/                PostgreSQL-polling Docker worker and isolated build executor
frontend/
  src/
    App.tsx                 existing dark Monaco IDE and authenticated project UI
    api.ts                  cookie-authenticated API client
    styles.css              IDE, dashboard, auth, and project creation styles
  vite.config.ts            local FastAPI proxy
docker/
  runners/                  planned pinned, hardened toolchain images
docs/
  architecture.md           this design and phased plan
```

## 6. Phased implementation plan

1. **Backend foundation, database schema, authentication.** Create FastAPI structure, Supabase token verification, normalized models, health endpoints, local Compose environment, and HttpOnly-cookie web sessions. The current starter implements this slice.
2. **Project management.** The dashboard lists, searches, filters, creates, renames, duplicates, and deletes owner-scoped projects through the API. Board/SDK registry and saved profile flows are implemented separately.
3. **File storage.** Add private object-storage adapter, safe hierarchical paths, autosave revisions, limits, delete/rename, and immutable snapshots. Never put source bodies in metadata rows.
4. **SDK registry.** The local starter seeds versioned board and SDK entries for the six initial environments, exposes compatible catalog routes, and stores a selected board/SDK/profile per project. The compiler resolver builds a trusted adapter profile from that server-side mapping. Registry entries intentionally have no pinned worker image digests yet; review and register images before enabling compilation.
5. **Build jobs and worker.** The owner-scoped API snapshots source, records queued jobs, lists history/logs, and streams verified artifacts. The worker polls PostgreSQL and runs digest-pinned images in network-disabled, bounded containers. The IDE polls status; logs are persisted when jobs finish. No cloud worker or toolchain image is provisioned.
6. **Cloud queue and storage.** Migrate database polling to SQS or another durable queue, add short-lived download URLs, cancellation, streaming log events, retry/dead-letter handling, and S3 lifecycle policies.
7. **Web IDE and extension.** The existing dark React/TypeScript + Monaco IDE, dashboard, saved project files, build status/history, logs, and artifact downloads use authenticated APIs. Add the shared WebExtensions codebase for Chrome, Edge, and Firefox with browser-specific packaging and short-lived one-time SSO. Safari compatibility follows after the initial release.
8. **Firmware flashing.** Download an authorized artifact and flash through Web Serial/WebUSB on the user's device, with explicit permissions and board-specific protocols; offer a local agent only when needed.
9. **AWS deployment and hardening.** First run locally; then integrate Cognito and S3; deploy lightweight FastAPI routes behind API Gateway and Lambda; deploy queue-driven Docker compiler workers on EC2 from ECR; connect the React IDE; package/test browser extensions; finally tune usage, retention, quotas, and scaling. Add Alembic migrations, rate limits, audit events, vulnerability scanning, backups/retention, observability, load/security tests, and production deployment documentation. Never put compilers or full builds in Lambda.

## 7. Security and operational requirements

- Verify signature, issuer, audience, expiry, and subject on every API request. Supabase passwords are never accepted by project services or written to logs.
- Filter every project/file/build/artifact query by the authenticated owner. Add PostgreSQL row-level security as defense in depth for hosted deployments.
- Apply content length limits and path normalization before storage. Store untrusted source as data; never shell-expand client fields.
- Builds use pinned toolchain images and per-job workspaces. The cloud worker service needs Docker Engine access; never expose that socket to the API or any compiler container. Do not mount API credentials or other tenants' data into a runner.
- Disable worker outbound networking by default. If dependency downloads are enabled later, use a vetted cache/proxy and strict allow-list.
- Set queue concurrency, wall-clock timeouts, CPU/memory/PID quotas, disk limits, and log-size limits. The starter applies time/CPU/memory/PID/log/source/artifact caps, but its named Docker volume has no disk quota yet; add a host-level disk limit before public use.
- Store artifacts in a private bucket, bind downloads to owner authorization, and expire short-lived signed URLs. Keep server encryption keys and service-role credentials out of the extension and frontend.
- Add structured logs with request/job IDs; redact tokens, passwords, signed URLs, and source contents.
- Use schema migrations in production. `create_all` is only a local development convenience.

## 8. Local development configuration

`docker-compose.yml` starts PostgreSQL, Redis, and the API. The API uses a persistent `projectfiles` volume unless the optional private Supabase Storage adapter is configured. Redis is not used by the current database-polling worker. The local prototype currently uses Supabase Auth with HttpOnly access/refresh cookies for the website; bearer tokens remain accepted for API clients. Vite proxies `/api` to FastAPI. The worker must run separately on a cloud host with Docker Engine access and shared database/private-object-storage access; never mount the Docker socket into the API. The cloud target uses Cognito, API Gateway, Lambda, S3, SQS, EC2, ECR, and CloudWatch. AWS deployment has not been provisioned. See [`deployment.md`](deployment.md) for the staged migration, database comparison, budget controls, cost model, and service limits. Never store cloud credentials in the extension or frontend.

### Manual API verification

1. Copy `.env.example` to `.env`, configure `SUPABASE_URL` and `SUPABASE_ANON_KEY`, then start Compose and Vite as described in the root README.
2. Create an account from the website. Supabase may require email confirmation according to its Auth settings.
3. Sign in from the website. The backend sets HttpOnly access/refresh cookies; JavaScript does not receive the tokens. `GET /api/v1/auth/me` confirms the current account.
4. Create a project from the dashboard. Confirm it appears in the project list after reload; `POST /api/v1/projects`, `GET /api/v1/projects`, and `GET /api/v1/projects/{id}` are also documented in Swagger.
5. Use a second account and confirm its list is separate. Requesting the first project's ID while signed in as the second account should return `404`.

Bearer access tokens from the Supabase Auth response can still be used with Swagger's Authorize control for direct API work. Automated unit, integration, and adversarial isolation tests remain future work.

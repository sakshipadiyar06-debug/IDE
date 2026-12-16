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

The initial implementation uses PostgreSQL through Supabase for metadata and AWS S3 for file bytes. The normalized project/file tree, SDK-to-board compatibility, dependencies, build history, and artifact relationships are relational and benefit from constraints, joins, migrations, and local PostgreSQL parity. Supabase is an external managed database/auth provider with its own plan and limits; when AWS Cognito is integrated, use Cognito as the identity authority and Supabase PostgreSQL only as the metadata store. If eliminating the external database is a stronger requirement, use DynamoDB with a documented single-table access-pattern design (owner-project list, project tree, SDK/board lookup, job timeline, artifact lookup) and conditional writes; do not translate the relational schema table-for-table.

File paths are normalized relative paths. The API rejects absolute paths, `..`, control characters, duplicate normalized paths, oversized uploads, and attempts to access a project not owned by the caller. Object storage buckets are private. Presigned URLs are short-lived and scoped to a single key and operation.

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

`queued -> running -> succeeded | failed | timed_out | cancelled`. Only a worker may move `queued` to `running` or terminal states. Updates are conditional on the current state and worker lease. API clients can request a cancellation but cannot set a successful result. Artifacts are immutable and are visible only after a successful job is finalized.

## 4. API surface

All routes are versioned under `/api/v1`. Endpoints marked **implemented** exist in the starter API. The others are design contracts for later phases.

| Method | Route | Auth | Purpose |
| --- | --- | --- | --- |
| `POST` | `/auth/signup` | Public | Forward account signup to Supabase Auth (**implemented**) |
| `POST` | `/auth/token` | Public | Exchange password for Supabase session (**implemented**) |
| `GET` | `/auth/me` | Bearer | Return the verified user subject/email (**implemented**) |
| `GET/POST` | `/projects` | Bearer | List/create caller-owned projects (**implemented**) |
| `GET/PATCH/DELETE` | `/projects/{project_id}` | Bearer | Read/update/delete a caller-owned project (GET **implemented**) |
| `GET/POST` | `/projects/{project_id}/files` | Bearer | List files/create file or folder metadata; bytes in object storage |
| `GET/PUT/DELETE` | `/projects/{project_id}/files/{file_id}` | Bearer | Read, autosave with revision/ETag, or delete a file |
| `POST/GET` | `/projects/{project_id}/versions` | Bearer | Create/list immutable snapshots |
| `GET` | `/boards`, `/sdks` | Bearer/public-read | Supported board and SDK registry |
| `PUT` | `/projects/{project_id}/sdk` | Bearer | Select board, SDK version, framework/config |
| `GET/POST/DELETE` | `/projects/{project_id}/dependencies` | Bearer | Manage pinned dependencies |
| `POST` | `/projects/{project_id}/builds` | Bearer | Validate ownership/configuration and enqueue build |
| `GET` | `/builds/{build_id}` | Bearer | Return status, bounded logs, and artifacts |
| `GET` | `/builds/{build_id}/events` | Bearer | WebSocket or SSE status/log stream |
| `GET` | `/artifacts/{artifact_id}/download` | Bearer | Authorize then issue short-lived download URL |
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
      dependencies.py       bearer principal and DB session dependencies
      router.py             API version router
      routes/               auth and project endpoints
    models/                 normalized SQLAlchemy entities
    schemas/                request/response validation
    services/               Supabase auth adapter and project logic
    storage/                planned object storage adapters
    compiler/               planned toolchain/build interfaces
    workers/                planned queue task entry points
docker/
  runners/                  planned pinned, hardened toolchain images
docs/
  architecture.md           this design and phased plan
```

## 6. Phased implementation plan

1. **Backend foundation, database schema, authentication.** Create FastAPI structure, Supabase token verification, normalized models, health endpoints, and local Compose environment. Current starter implements this slice.
2. **Project management.** Add ownership-safe project lifecycle and board/SDK selection. Basic create/list/read project APIs are included to validate ownership in context.
3. **File storage.** Add private object-storage adapter, safe hierarchical paths, autosave revisions, limits, delete/rename, and immutable snapshots. Never put source bodies in metadata rows.
4. **SDK registry.** Seed vetted board and SDK catalog entries with pinned versions, build profiles, compiler versions, dependencies, image digests, output formats, and compatibility constraints. Reject unsupported combinations before queueing. The schema has these fields; catalog seed and management APIs are still required.
5. **Compilation engine.** Adapter contracts and fixed-argument build-plan generation are present for Arduino CLI, PlatformIO, ESP-IDF, STM32, MicroPython/`mpy-cross`, and Pico/CMake. Add the worker-side runner that executes those plans only in bounded, non-root, network-restricted isolated containers. Persist full output with a bounded API tail.
6. **Queue and artifacts.** Add Redis/Celery, durable job state transitions, leases/timeouts/cancellation, artifact checksums, private object storage, and SSE/WebSocket updates.
7. **Web IDE and extension.** A dark React/TypeScript + Monaco workspace preview is present. Connect it to authenticated API-backed project/file state, board/SDK catalog, build panels, and artifacts; then add the shared WebExtensions codebase for Chrome, Edge, and Firefox with browser-specific packaging and short-lived one-time SSO. Safari compatibility follows after the initial release.
8. **Firmware flashing.** Download an authorized artifact and flash through Web Serial/WebUSB on the user's device, with explicit permissions and board-specific protocols; offer a local agent only when needed.
9. **AWS deployment and hardening.** First run locally; then integrate Cognito and S3; deploy lightweight FastAPI routes behind API Gateway and Lambda; deploy queue-driven Docker compiler workers on EC2 from ECR; connect the React IDE; package/test browser extensions; finally tune usage, retention, quotas, and scaling. Add Alembic migrations, rate limits, audit events, vulnerability scanning, backups/retention, observability, load/security tests, and production deployment documentation. Never put compilers or full builds in Lambda.

## 7. Security and operational requirements

- Verify signature, issuer, audience, expiry, and subject on every API request. Supabase passwords are never accepted by project services or written to logs.
- Filter every project/file/build/artifact query by the authenticated owner. Add PostgreSQL row-level security as defense in depth for hosted deployments.
- Apply content length limits and path normalization before storage. Store untrusted source as data; never shell-expand client fields.
- Builds use pinned toolchain images and per-job workspaces. Do not mount the API filesystem, credentials, Docker socket, or other tenants' data into a runner.
- Disable worker outbound networking by default. If dependency downloads are enabled later, use a vetted cache/proxy and strict allow-list.
- Set queue concurrency, wall-clock timeouts, CPU/memory/PID quotas, disk limits, and log-size limits. Clean workspaces on every exit path.
- Store artifacts in a private bucket, bind downloads to owner authorization, and expire short-lived signed URLs. Keep server encryption keys and service-role credentials out of the extension and frontend.
- Add structured logs with request/job IDs; redact tokens, passwords, signed URLs, and source contents.
- Use schema migrations in production. `create_all` is only a local development convenience.

## 8. Local development configuration

`docker-compose.yml` starts PostgreSQL, Redis, and the API. The initial API does not yet consume Redis; Redis is present for the next worker phase. The local prototype currently uses Supabase Auth; the cloud target described above uses Cognito, API Gateway, Lambda, S3, SQS, EC2, ECR, and CloudWatch. AWS deployment has not been provisioned. See [`deployment.md`](deployment.md) for the staged migration, database comparison, budget controls, cost model, and service limits. Never store cloud credentials in the extension or frontend.

### Manual API verification

1. Create a user through `POST /api/v1/auth/signup` or Supabase's dashboard.
2. Call `POST /api/v1/auth/token` with the account email/password.
3. Copy `access_token` from the response and call `GET /api/v1/auth/me` with `Authorization: Bearer <token>`.
4. Call `POST /api/v1/projects`, then `GET /api/v1/projects` and `GET /api/v1/projects/{id}`.
5. Repeat project listing with a second account; it must not return the first account's projects. Try the first project's ID using the second token; the API should return `404`.

These are manual smoke-check instructions; automated unit, integration, and adversarial isolation tests are part of Phase 9.

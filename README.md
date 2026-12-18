# Cloud Firmware Studio

**Cloud Firmware Studio** is a browser-based IDE for embedded firmware development—similar to VS Code, built specifically for microcontrollers.

You can write multi-file firmware projects in the browser, save them securely to the cloud, compile them on isolated cloud build servers, and connect a physical board over USB to monitor serial logs and flash verified firmware.

> Detailed security notes, database design, and AWS cost plans live in [`docs/architecture.md`](docs/architecture.md) and [`docs/deployment.md`](docs/deployment.md).

---

## How It Works (3 Separate Steps)

Cloud Firmware Studio deliberately keeps these three workflows separate:

1. **Save** — Your source files and folders are saved automatically to cloud storage via the backend API (using SHA-256 revision checks so older tabs never overwrite newer edits).
2. **Compile (Cloud Only)** — Clicking **Build** sends a snapshot of your project to an isolated Docker build worker on the cloud server. The browser never compiles firmware locally, and no board needs to be plugged in.
3. **Flash & Run (Browser Only)** — Once a build succeeds, the browser downloads the build's flashing manifest and firmware binaries, checks their SHA-256 checksums, and talks to your USB board directly using browser hardware APIs (**Web Serial** in Chrome/Edge). The cloud server never touches your USB port.

---

## System Architecture

```mermaid
flowchart TB
  subgraph Browser["Your Browser (React + Monaco IDE)"]
    IDE["Code Editor & File Explorer"]
    USB["Web Serial Monitor & Flash Manager"]
    Board["Physical MCU Board (USB)"]
    USB -. "Explicit user permission" .-> Board
  end

  subgraph CloudAPI["Backend API (FastAPI)"]
    API["REST API (/api/v1)"]
    Auth["Supabase Auth (JWT + HttpOnly Cookies)"]
    DB[("PostgreSQL\nUsers, Projects, SDKs, Builds")]
    Store[("Private Object Storage\nSource Files, Logs, Binaries")]
  end

  subgraph BuildTier["Cloud Compiler Tier (Separate Host)"]
    Worker["Build Worker\n(Polls Queued Jobs)"]
    Docker["Isolated Docker Container\n(No Network, Non-Root)"]
    Worker --> Docker
  end

  IDE -- "Save / Browse / Build Requests" --> API
  USB -- "Download Manifest & Verified Firmware" --> API
  API --> Auth
  API --> DB
  API --> Store
  Worker --> DB
  Worker --> Store
```

### What Each Part Does

| Part | Technology | Responsibility |
| --- | --- | --- |
| **Frontend IDE** | React, TypeScript, Vite, Monaco Editor | Dashboard, project creation, nested file explorer, code editor, autosave, build logs, Serial Monitor, and flash verification. |
| **Backend API** | Python, FastAPI, SQLAlchemy | Authentication, strict per-user ownership checks, file/project CRUD, SDK & board catalog, build queuing, artifact downloads, and flash manifests. |
| **Database** | PostgreSQL (local or Supabase) | Stores metadata only: users, projects, file paths, boards, SDK versions, build jobs, and artifact checksums. |
| **Object Storage** | Local volume, Supabase Storage, or AWS S3 | Stores actual file contents, build source ZIPs, compiler logs, and firmware binaries (`.bin`, `.hex`, `.elf`, `.uf2`, `.mpy`). |
| **Build Worker** | Python worker + Docker Engine | Picks up queued builds and runs compiler tools inside a locked-down container with no network access and CPU/memory/time limits. |
| **Hardware Layer** | Web Serial API + Web Crypto | Runs in Chrome/Edge on HTTPS or `localhost`. Verifies firmware hashes before USB operations and streams live serial output. |

---

## Supported Environments & Boards

| Environment | Starter Boards | Output Files | How Flashing Works |
| --- | --- | --- | --- |
| **Arduino CLI** | Uno R3, ESP32 DevKit V1, ESP32-S3 | `.bin`, `.hex`, `.elf` | Serial uploader (`avr-stk500` / `esptool-serial`) |
| **PlatformIO** | Uno R3, ESP32 DevKit V1, ESP32-S3 | `.bin`, `.hex`, `.elf` | Serial uploader (`avr-stk500` / `esptool-serial`) |
| **ESP-IDF** | ESP32 DevKit V1, ESP32-S3 | `.bin`, `.elf` | Multi-image offsets (ESP32 bootloader `0x1000`, S3 `0x0`, partition table `0x8000`, app `0x10000`) |
| **STM32** | NUCLEO-F446RE | `.elf`, `.hex`, `.bin` | Base flash address `0x08000000` (UART/DFU) |
| **Pico SDK** | Raspberry Pi Pico, Pico W, Pico 2 | `.uf2`, `.elf`, `.bin` | Hold `BOOTSEL` and copy `.uf2` to `RPI-RP2` drive |
| **MicroPython** | ESP32/S3, STM32, Pico/W/2 | `.mpy` *(optional)* | File transfer over REPL to a board already running MicroPython |

---

## Project Structure

```text
IDE/
├── backend/
│   ├── app/
│   │   ├── api/routes/       # Auth, projects, files, boards/SDKs, builds, flash manifests
│   │   ├── compiler/         # CompilerManager + 6 environment adapters
│   │   ├── models/           # PostgreSQL SQLAlchemy tables
│   │   ├── schemas/          # Pydantic request/response models
│   │   ├── services/         # Auth, catalog seeding, templates, flash manifest logic
│   │   ├── storage/          # Local, Supabase Storage, and AWS S3 adapters
│   │   └── workers/          # Isolated Docker build worker & executor
│   └── tests/                # Unit tests for compiler adapters & flash manifests
├── frontend/
│   └── src/
│       ├── App.tsx           # Dashboard, Monaco IDE, Build & Serial Monitor UI
│       ├── api.ts            # Cookie-authenticated API client
│       └── hardware/         # Browser compatibility check, Web Serial, flash verification
├── docs/
│   ├── architecture.md       # Full technical design & security rules
│   └── deployment.md         # AWS & Supabase deployment and cost guide
├── docker-compose.yml        # Local PostgreSQL, Redis, and FastAPI setup
└── .env.example              # Environment variable template
```

---

## Quick Start (Run Locally)

### Prerequisites
- **Docker Desktop** (with Compose)
- **Node.js 20.19+** (or 22.12+) and **npm**
- A **Supabase** project with Email/Password Auth enabled

### Steps

1. **Configure environment variables**
   Copy `.env.example` to `.env` and fill in your `SUPABASE_URL` and `SUPABASE_ANON_KEY`.
   *(Leave `SUPABASE_DATABASE_URL` blank to use the local PostgreSQL container, and keep `STORAGE_BACKEND=local`.)*

2. **Start the backend API and database**
   ```powershell
   docker compose up --build
   ```
   API docs will be available at [http://localhost:8000/docs](http://localhost:8000/docs).

3. **Start the frontend IDE** (in a second terminal)
   ```powershell
   cd frontend
   npm ci
   npm run dev
   ```
   Open [http://localhost:5173](http://localhost:5173) in Chrome or Edge.

---

## Running Tests

From `backend/`:

```powershell
python -m unittest discover -s tests -v
```

---

## Deploying Online (Overview)

To access the IDE over HTTPS (required for Web Serial outside `localhost`):

- **Database & Auth:** Supabase Free tier (enable Email/Password Auth + create a private `project-files` Storage bucket).
- **Backend API:** Deploy `backend/Dockerfile` to Render, Railway, Fly.io, or AWS EC2 with `APP_ENV=production` and `STORAGE_BACKEND=supabase` (or `s3`).
- **Frontend:** Deploy `frontend/` to Vercel, Netlify, or Cloudflare Pages (`npm run build`, output `dist`). Proxy `/api/*` to your backend so `HttpOnly` session cookies work on the same origin.
- **Build Worker:** Run `python -m app.workers.build_worker` on a separate Docker host (never on the API server or AWS Lambda).

See [`docs/deployment.md`](docs/deployment.md) for the full AWS & Supabase walkthrough and cost notes.

---

## API Overview

All routes are prefixed with `/api/v1` and protected by `HttpOnly` session cookies (or Bearer tokens for API clients):

- **Auth:** `POST /auth/signup`, `/auth/token`, `/auth/refresh`, `/auth/logout` · `GET /auth/me`
- **Projects:** `GET / POST /projects` · `GET / PUT / DELETE /projects/{id}` · `POST /projects/{id}/duplicate`
- **Files:** `GET / POST /projects/{id}/files` · `GET / PUT / PATCH / DELETE /projects/{id}/files/{file_id}`
- **Boards & SDKs:** `GET /boards`, `/boards/{id}` · `GET /sdks`, `/sdks/{id}` · `GET / PUT /projects/{id}/sdk`
- **Builds & Flashing:** `POST / GET /projects/{id}/builds` · `GET /builds/{id}`, `/builds/{id}/logs`, `/builds/{id}/flash-manifest` · `POST /builds/{id}/cancel` · `GET /artifacts/{id}/download`

---

## Browser Support

| Browser | Editor, Projects, Builds & Downloads | Direct USB (Web Serial) |
| --- | --- | --- |
| **Chrome / Edge** (Desktop) | Supported | Supported (HTTPS or `localhost`) |
| **Firefox** | Supported | Not natively supported (download binaries & flash locally) |
| **Safari** (macOS) | Supported | Planned for later |

---

## Current Status

| Feature | Status |
| --- | --- |
| Authentication, user isolation & project dashboard | Done |
| Multi-file Monaco editor, folders, search & autosave | Done |
| Board & SDK registry + project build profile saving | Done |
| Build queue API, Docker worker code, logs, cancel & flash manifests | Done *(requires pinned Docker toolchain images on a worker host to run real compiles)* |
| Browser compatibility check, Web Serial Monitor & SHA-256 flash verification | Done *(wire-protocol JS flashers like `esptool-js` are next)* |
| Cloud hosting & AWS provisioning | Documented in [`docs/deployment.md`](docs/deployment.md), not yet provisioned |

> **Important limitations:** Starter SDK entries do not have pinned Docker image digests yet, so clicking **Build** is intentionally blocked until reviewed toolchain images are registered and cached on a worker host. Flashing currently verifies checksums, shows exact memory offsets/CLI commands, and opens the live Web Serial Monitor—it never fakes a flash.

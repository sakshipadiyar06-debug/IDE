# AWS deployment and cost plan

This plan describes the target deployment only. The repository is a local starter and has not provisioned AWS resources. Do not deploy until the account plan, region, budget alerts, and expected build hours have been reviewed.

## Target AWS layout

```mermaid
flowchart LR
  Web[Web IDE: works without extension] --> Cognito[Amazon Cognito]
  Ext[Chrome / Edge / Firefox extension] -->|single-use code exchange| APIGW
  Web --> APIGW[API Gateway HTTP API]
  APIGW --> Lambda[FastAPI + Mangum on Lambda]
  Lambda --> PG[(PostgreSQL via Supabase, initial metadata)]
  Lambda --> S3[(Private S3: source snapshots, logs, artifacts)]
  Lambda --> Queue[SQS build queue]
  Queue --> Start[Worker start/scale controller]
  Start --> EC2[On-demand EC2 Docker worker]
  EC2 --> ECR[ECR pinned compiler images]
  EC2 --> S3
  Lambda --> CW[CloudWatch]
  EC2 --> CW
```

API Gateway and FastAPI/Lambda handle identity validation, project/file metadata, signed S3 URLs, build submission, and status retrieval. Lambda must never run Arduino CLI, PlatformIO, ESP-IDF, STM32, MicroPython, or Pico compilation. SQS decouples requests from builds. A worker controller starts an EC2 worker only when work is queued, drains it, then stops it after an idle window. Use a dead-letter queue and bounded retries. For an MVP, cap active workers at one and queue extra jobs.

Keep project source objects and immutable snapshots in a private S3 bucket. Build scratch and object files live only in a per-job temporary worker directory. Store final artifacts and full logs back in S3; keep metadata in PostgreSQL (or DynamoDB) with a build ID, project, board, SDK/version, status, start/end times, warning/error counts, log object key, artifact names/types/checksums/size, and retention. The UI lists build history and obtains a fresh, short-lived download link only after authorization. Configure lifecycle cleanup for temporary uploads and expired artifacts, with an explicit retention policy for pinned builds.

Build containers run as non-root, without a Docker socket, with CPU/RAM/PID/disk/time limits, dropped capabilities, read-only base image, no credentials, and outbound network disabled except for a controlled dependency cache. Pin each compiler image by digest. Keep SDK caches on reusable worker EBS or a versioned cache bucket; never share writable job directories across users. Clean scratch files in a `finally`/shutdown path.

## Connecting the Supabase Free project

A dedicated Supabase Free project named `cloud-firmware-studio` has been created. The backend now has a local configuration slot for it, but the PostgreSQL connection becomes active only after `SUPABASE_DATABASE_URL` is filled in the ignored local `.env` file. The public project URL and publishable API key are present there for the Supabase Auth adapter; metadata still uses local PostgreSQL until the database URI is added.

The Supabase dashboard showed a healthy project and an IPv4 session-pooler connection at `aws-1-eu-west-1.pooler.supabase.com:5432`, database `postgres`, user `postgres.xsirhbzaslveklcubvtt`. In Supabase, open **Connect → Direct → Session pooler** and copy its URI. In the local `.env`, set `SUPABASE_DATABASE_URL` to the URI converted to SQLAlchemy's `postgresql+psycopg://` scheme, replace `[YOUR-DATABASE-PASSWORD]` privately, URL-encode special password characters, and append `?sslmode=require`. Do not commit `.env` or share the password in chat. The Compose API uses this value when set; when blank, it uses the local Compose PostgreSQL service. `AUTO_CREATE_SCHEMA=true` creates the starter tables on API startup for this development-only setup; production should use migrations and a least-privilege database role.

Object storage defaults to local: `STORAGE_BACKEND=local` writes under Compose's persistent `projectfiles` volume. For Supabase, create a private Storage bucket named `project-files` (or set `SUPABASE_STORAGE_BUCKET`), then set `STORAGE_BACKEND=supabase` and `SUPABASE_SERVICE_ROLE_KEY` in the ignored backend `.env`. For AWS, create a private S3 bucket, set `STORAGE_BACKEND=s3`, `S3_BUCKET`, and `AWS_REGION`. The S3 adapter uses the AWS SDK credential chain; on EC2, grant a narrowly scoped instance role access to the configured key prefix and do not add static AWS keys to the project. Block public access and grant only `s3:GetObject`, `s3:PutObject`, and `s3:DeleteObject` for that prefix. Supabase Storage use follows the project's plan limits. S3 request, storage, and transfer charges may apply; no bucket or AWS resources are created by this repository.

## Build worker implementation and activation boundary

The worker code is separate from the local Compose API. It polls PostgreSQL, claims queued jobs, uses a local Docker Engine to launch a restricted per-job compiler container, and writes logs/artifacts through the configured storage adapter. For an AWS host, configure `DATABASE_URL`, `STORAGE_BACKEND=s3`, `S3_BUCKET`, `S3_KEY_PREFIX`, and `AWS_REGION`; attach an EC2 role scoped to the selected S3 prefix and ECR image-pull permissions. The worker itself needs Docker Engine access, but the compiler containers never receive the Docker socket. Start the worker process with `python -m app.workers.build_worker` under a process manager after the host and toolchain images are configured.

The seed catalog intentionally has no Docker image digests. Build submission returns `409` until a reviewed image is registered in `sdk_registry.toolchain_image`, and the worker only runs an image already cached by its digest. There is no admin UI for image registration, image-building pipeline, SQS dispatch, or automatic EC2 start/stop controller yet. Do not expose public builds or start the worker until those pieces, host disk quotas, and build-image reviews are in place. EC2/EBS hours, ECR storage, S3 requests/storage/transfer, and CloudWatch usage can consume credits or incur charges. This repository did not create or activate any AWS resources.

## Database comparison and recommendation

| Concern | DynamoDB (AWS-native) | PostgreSQL through Supabase + S3 |
| --- | --- | --- |
| Cost | Can fit small workloads inside applicable free allowances; request patterns, indexes, backups, streams, and storage can add charges. | Supabase plan/limits apply separately; the smallest plan may be low-cost or free for development, but production guarantees and limits should be checked before relying on it. AWS S3 and workers remain separately billed. |
| Relational data | No joins or foreign keys; requires deliberate single-table keys/indexes and denormalized access patterns. | Natural fit for project ownership, hierarchical file metadata, SDK/board compatibility, dependencies, builds, artifacts, and version relationships. Constraints and transactions help protect data integrity. |
| Project hierarchy | Partition/sort key path patterns and tree queries need design; moving a folder may rewrite item keys. | Parent references and path uniqueness are straightforward; recursive queries are available if needed. |
| SDK/toolchain relations | Catalog and compatibility records must be modeled as lookup items and secondary indexes. | Many-to-many SDK/board compatibility and version pinning are direct relational tables. |
| Build history | Efficient with project partition + time-sort key; query shapes must be known in advance. | Time-ordered project history with artifact joins and administration queries is simple. |
| Scale | High managed scale and flexible throughput; access patterns must be designed early. | Faster to build and evolve for this relational product; scaling requires choosing a suitable managed plan/database size. |
| Developer experience | AWS-native IAM, but more schema/access-pattern work and local emulation setup. | Familiar SQL, migrations, local parity, and the existing starter's SQLAlchemy schema. |

**Recommendation for the first implementation:** keep the current normalized PostgreSQL design and use Supabase PostgreSQL for metadata while using Cognito as the production identity provider and S3/EC2/ECR for AWS runtime, file storage, and compilation. Keep the database behind a repository/service boundary. This avoids forcing the project's relational SDK/board/build model into a NoSQL access pattern during early product development. If an all-AWS-native deployment becomes a firm requirement, choose DynamoDB before production and design a single-table schema from measured access patterns; do not make a superficial table-for-table conversion. The local prototype's current Supabase Auth integration is transitional and must be replaced or disabled when Cognito is introduced.

## Cross-browser release plan

- The React web IDE is the primary app and must support project editing/build workflows by itself in Chrome, Edge, and Firefox. The extension is optional.
- Maintain one shared extension source tree on the WebExtensions API. Use browser-compatible APIs and a small compatibility wrapper/polyfill; keep per-browser manifests and build packaging configuration separate. Avoid privileged APIs only available in Chromium.
- Chrome and Edge use the Chromium package; Firefox gets a Firefox manifest/settings build and is tested independently. Include browser-specific extension identifiers/metadata only in their target package.
- Use OAuth/OIDC authorization-code flow with PKCE for the website. If the extension needs to open an authenticated web session, request a short-lived, single-use backend code scoped to the user/session and exchange it over HTTPS. Never store a Cognito client secret in a browser package or copy a website token from local storage.
- Safari on macOS remains a later compatibility target and is not a blocker for the first release. Keep browser APIs isolated so a later Safari wrapper can be added without changing project or build services.
- All browser clients use the same Cognito user identity and project API. Do not create extension-only project storage.

## Staged rollout

1. Develop the web/API locally with Docker Compose and PostgreSQL. Firmware compilation remains disabled in local Compose; the separate worker code is intended for a cloud host.
2. Integrate Cognito for authentication and S3 for private source snapshots/artifacts. Confirm owner checks use the verified Cognito `sub` and all bucket access is private.
3. Put FastAPI behind API Gateway HTTP API and Lambda (Mangum) for lightweight API operations. Keep timeouts, memory, payload sizes, CORS, JWT issuer/audience, and secret storage explicit.
4. Add SQS job dispatch and Docker workers on EC2. Build and review pinned compiler images, push them to ECR, preload them on workers, then limit concurrency and stop workers after queue drain. Do not compile inside Lambda.
5. Connect the React IDE to project/file/build APIs and extend the current status polling/log views with live build state, diagnostics, and event streaming.
6. Package the shared WebExtensions code for Chrome, Edge, and Firefox. Test the web IDE independently with extensions disabled. Add Safari later.
7. Review usage, alarms, build limits, cleanup, log retention, and a monthly cost estimate before expanding concurrency or retention.

## Free tier and estimated costs

Estimate scope: **US East (N. Virginia), USD, one Linux x86 worker, no taxes, no paid support, no custom domain/CDN, no NAT Gateway, low API volume, and no internet egress estimate**. Pricing and Free Tier eligibility change; verify the current account's Billing console and AWS Pricing Calculator before creating resources. New AWS customers may receive up to $200 in credits under current offers, but eligibility, account plan, service coverage, and expiry vary. Credits are temporary and are not a service price. The new free account plan is time-limited; after credit or eligibility limits, usage may be billed at standard rates.

| Service | Low-usage expectation / allowance | Cost driver and caveat |
| --- | --- | --- |
| Cognito | Free allowance depends on sign-in method and user-pool tier; some federation has a 50 monthly active user allowance. | Authentication tier, MAUs, advanced security, and machine-to-machine token use can cost. Do not assume every Cognito mode is free. |
| API Gateway HTTP API | New-account offer lists 1 million API calls/month for up to 12 months. | Requests and data transfer after the offer. |
| Lambda | 1 million requests and 400,000 GB-seconds/month in the standard free allowance. | Runtime duration, memory, architecture, and provisioned concurrency. Keep functions short; compiles remain on EC2. |
| S3 | Pay per stored byte, request, data retrieval, and transfer; new account credits may offset eligible usage. | At a commonly listed US East Standard rate around $0.023/GB-month, 5 GB averages about $0.12/month before requests/transfer. Check current S3 price and region. |
| PostgreSQL/Supabase | Separate vendor plan; local Compose can be used while developing. | Hosted database plan, compute, storage, backups, egress, and sleep/availability limits. Not an AWS free allowance. |
| DynamoDB (if selected) | AWS documents 25 GB storage and 25 provisioned RCU/WCU as always-free eligibility for Standard tables. | On-demand requests, excess provisioned capacity, backups, streams, and indexes can cost; verify the account's plan/region. |
| SQS | 1 million requests/month free for all customers per current pricing. | Additional requests, FIFO rates, and data transfer. |
| EC2 worker | No compute cost while stopped; instance usage is metered while running. | A Linux `t3.large` in us-east-1 is listed at about **$0.0835/hour**: about **$3.34 for 40 running hours** or **$60.96 if left on for 730 hours**, before EBS, CPU-credit overage, data transfer, and logs. It is a cost illustration, not a guaranteed suitable compiler size. Stopped instances still retain billed EBS storage. |
| EBS | Some new-account offers include 30 GB, subject to eligibility and dates. | Example 30 GiB gp3 at $0.08/GiB-month is about **$2.40/month** if continuously allocated, unless covered by an applicable offer. Volumes remain billable when the instance is stopped. |
| ECR | New private ECR customers get 500 MB/month for one year; public storage has separate free terms. | Private image storage above allowance and transfer. Several pinned toolchain images can exceed 500 MB quickly. |
| CloudWatch | Current offers include limited free logs/metrics; allowance and account-plan details vary. | Log ingestion, retention, custom metrics, alarms, dashboards, and queries. For US East, standard application log ingestion is listed around $0.50/GB before free allowances. Set short retention for verbose compiler output and archive needed logs to S3. |

An idle API/storage prototype can remain within applicable credits/allowances at small scale, but there is no universal $0 monthly guarantee. **The dominant avoidable cost is an idle worker:** an always-running `t3.large` is roughly $61/month for compute alone, while 40 on-demand build hours are roughly $3.34 plus persistent disk and ancillary charges. A worker with sufficient memory/CPU may need a larger instance; high CPU on burstable T3 can incur credit charges. Model realistic toolchain builds before choosing an instance family. A NAT Gateway, load balancer, managed PostgreSQL/RDS, sustained CloudWatch ingestion, large ECR images, artifact downloads/egress, and multiple warm workers can materially increase spend.

Before any AWS activation:

1. Choose the account plan and region; inspect the current Free Tier/credit balance.
2. Enable Free Tier usage alerts and configure an AWS Budgets monthly cost budget plus service-specific usage alerts. Alerts notify; they are not a hard spending cap.
3. Tag resources by environment and owner. Set CloudWatch retention, S3 lifecycle rules, SQS DLQ, worker concurrency limit, and an automatic stop policy.
4. Use the AWS Pricing Calculator with expected stored GB, API calls, log volume, ECR image GB, worker instance-hours, EBS GB-month, and artifact egress.
5. Review the estimate and billing dashboard before creating paid resources. No account credentials belong in this repository.

## Hardware flashing boundary

Compilation is always cloud-side. Flashing is a separate operation initiated by the user after downloading an authorized artifact. Web Serial/WebUSB can cover compatible browsers and boards where supported. For broader OS/browser/board coverage, offer a separately installed local flashing agent that authenticates with a short-lived device/session credential, downloads the selected artifact, and invokes the appropriate local vendor tool. The agent is optional; the web IDE and cloud build workflow remain useful without it. MicroPython source-file upload and board firmware customization are separate operations.

## Current implementation status

The local starter includes Supabase JWT verification and HttpOnly cookie sessions, an authenticated project dashboard, owner-scoped hierarchical file/folder APIs, Monaco autosave with revision checks, local/Supabase/S3 object-storage adapters, a seeded board/SDK catalog, owner-scoped build profiles, build submission/history APIs, and a cloud Docker worker implementation. The seed catalog has no pinned worker image digests, so build submission is rejected. S3 support is code only; no bucket, IAM role, or AWS resources have been provisioned. The worker is not started by local Compose. Local database and Supabase credentials are supplied through the ignored `.env`; this repository does not contain those credentials. Cognito, API Gateway/Lambda deployment, SQS, EC2 worker provisioning, ECR images, CloudWatch wiring, browser extension packages, usable cloud compilation, and flashing are **not yet implemented or provisioned**. Follow the stages above; do not treat the design as an active cloud service.

## Official pricing references

- [AWS Free Tier and account plans](https://aws.amazon.com/free/)
- [API Gateway pricing](https://aws.amazon.com/api-gateway/pricing/)
- [Lambda pricing](https://aws.amazon.com/lambda/pricing/)
- [Cognito pricing](https://aws.amazon.com/cognito/pricing/)
- [S3 pricing](https://aws.amazon.com/s3/pricing/)
- [DynamoDB pricing](https://aws.amazon.com/dynamodb/pricing/)
- [EC2 T3 instance prices](https://aws.amazon.com/ec2/instance-types/t3/)
- [EBS pricing](https://aws.amazon.com/ebs/pricing/)
- [SQS pricing](https://aws.amazon.com/sqs/pricing/)
- [ECR pricing](https://aws.amazon.com/ecr/pricing/)
- [CloudWatch pricing](https://aws.amazon.com/cloudwatch/pricing/)
- [AWS Free Tier usage alerts](https://docs.aws.amazon.com/awsaccountbilling/latest/aboutv2/tracking-free-tier-usage.html)

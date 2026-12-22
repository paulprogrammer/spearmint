# Pepperminto Enhanced: Architecture Review and Recommendations

> [!NOTE]
> **Historical baseline (`v0.3.0`)**: This document captured the original architecture review prior to the Spearmint rename, the Vite 6 migration, the `/api/v2` bounded-domain microservice decomposition, the HttpOnly-cookie Nginx BFF, and the GitHub Actions CI + Playwright E2E suite. Most P0–P2 items (default-deny policies, PostHog/bootstrap removal, tripartite health probes, strict OpenAPI 3.1.0 contracts, `/runtime-config.js`, HttpOnly cookies, `tsc --noEmit` + Vitest + Playwright CI) are now implemented. See [README.md](README.md) and [apps/client/README.md](apps/client/README.md) for current architecture and operational workflows.

## Prioritized Implementation List

| Priority | Item | Category | Effort | Outcome |
| :--- | :--- | :--- | :--- | :--- |
| **P0** | Enforce default-deny route policies (`public`, `portal`, `staff`, `admin`) plus `resource::action` permissions in `preHandler` | Security / API | 0.5 to 1 day | Closes IDOR and privilege escalation across legacy staff controllers |
| **P0** | Gate `admin@admin.com` / `1234` bootstrap behind `BOOTSTRAP_LOCAL_ADMIN=true` and remove upstream PostHog telemetry (`apps/api/src/lib/hog.ts`) | Security / Hygiene | 0.5 day | Removes default credential foot-gun and unauthorized outbound phone-home |
| **P0** | Lock down CORS (`CORS_ALLOWED_ORIGINS`) and harden session/JWT lifetimes and cookie flags | Security | 0.5 day | Eliminates wildcard CORS alongside cookie-authenticated API routes |
| **P1** | Add `/livez`, `/readyz` (DB check), `/healthz` endpoints and structured Fastify request logging | Observability | 0.5 day | Accurate readiness gating and visibility into API latency and errors |
| **P1** | Tighten Fastify request/response JSON schemas (remove `additionalProperties: true`, separate portal vs staff DTOs, clear AJV warnings) | API Contract | 1 to 2 days | Prevents accidental Prisma field leakage and enforces strict input validation |
| **P1** | Migrate ticket attachments from RWO PVC to Google Cloud Storage via Workload Identity (`StorageProvider` interface) | Availability / Scaling | 1.5 to 2 days | Eliminates `Recreate` rollout downtime (`503` windows) and unlocks `replicas >= 2` |
| **P1** | Extract email polling from `main.ts` into a standalone worker/CronJob with Postgres advisory lock and `EmailIngestionProvider` interface | Scaling / Extensibility | 1.5 to 2 days | Prevents duplicate ticket creation at `replicas >= 2` and enables non-IMAP ingestion |
| **P2** | Version the Helm chart in Git, mount `authentik-blueprint.yaml` declaratively via ConfigMap, and add CI migration/integration tests against Postgres | IaC / CI/CD | 2 to 3 days | Reproducible deploys and pre-deploy detection of SQL/FIPS migration bugs |
| **P2** | Serve runtime frontend config (`/runtime-config.js` via Nginx `envsubst`) instead of baking `BASE_URL` at image build time | Deployment | 0.5 to 1 day | Makes `pepperminto-client` immutable and environment-agnostic |
| **P2** | Burn down `//@ts-nocheck` across core controllers and gate CI on `tsc --noEmit` + Trivy image scans | Maintainability | 1 to 2 days | Catches query and handler regressions before container build |
| **P3** | Migrate Postgres off shared `gitea/postgresql-0` to Cloud SQL (production) or CloudNativePG with GCS WAL backups (sandbox) | Data Platform | 2 to 3 days | Isolates Gitea/Authentik/Pepperminto failure domains and adds PITR backups |
| **P3** | Add `readOnlyRootFilesystem: true`, `capabilities.drop: ["ALL"]`, `seccompProfile: RuntimeDefault`, and namespace `NetworkPolicy` | Cluster Hardening | 1 day | Enforces least-privilege pod execution and egress boundaries |
| **P3** | Convert `apps/knowledge-base` to static `nginx:alpine-slim` export (or disable in production values if unused) | Efficiency | 0.5 to 1 day | Removes redundant Next.js server runtime from the cluster |
| **P3** | Introduce a strictly typed, resource-oriented `/api/v2` surface only when exposing Pepperminto to external integrators, CLI, or MCP tools | API Evolution | 2 to 4 days | Clean external integration contract without breaking existing UI routes |

---

## Executive Summary

Pepperminto Enhanced (`v0.3.0`) now runs on GKE with a split container topology: a static Next.js frontend served by `nginx:alpine-slim` (23.4 MB), a distroless Node.js 22 Fastify API (252 MB), a dedicated Prisma migration `initContainer`, Google Cloud IAP SSO for `@barefootcoders.com` staff, Authentik OIDC delegation for external users, and a multi-tenant `Client -> BusinessUnit <-> User` authorization model.

That work eliminated the worst container bloat and closed the initial authentication gaps. The remaining architectural risks sit in six areas: single-replica downtime caused by local disk uploads, an in-process email poller that blocks horizontal scaling, authorization gaps on legacy API routes, a shared single-node Postgres blast radius, runtime environment coupling in the static frontend, and missing CI/CD guardrails.

This document reviews the current system as built and lays out prioritized recommendations with concrete trade-offs.

---

## Current Architecture Snapshot

```mermaid
flowchart LR
    Internet["External & Staff Browsers"] --> GW["GKE Gateway (HTTPS)"]
    GW -->|"/api/v1/auth/iap/*"| IAP["Service: pepperminto-iap\n(GCPBackendPolicy IAP)"]
    GW -->|"/api/v1/*"| API["Service: pepperminto-api\n(Distroless Node 22, 1 replica)"]
    GW -->|"/"| Client["Service: pepperminto\n(nginx:alpine-slim, static SPA)"]
    IAP --> API
    API --> PVC[("RWO PVC\n/app/uploads")]
    API --> PG[("Shared Bitnami Postgres\ngitea/postgresql-0")]
    API -.->|"10s setInterval"| IMAP["External IMAP Server"]
    Client -.->|"OIDC PKCE"| Authentik["Authentik\n(gitea namespace)"]
    Authentik --> PG
```

### What Is Working Well

* **Minimal runtime attack surface**: Splitting the monolith into a static Nginx container and a distroless non-root (`65532`) API image removed shell binaries, package managers, and Next.js server overhead from the request path.
* **Path-scoped dual authentication**: Isolating IAP to `/api/v1/auth/iap/*` lets `@barefootcoders.com` staff authenticate through Google-managed IAP while external customers use Authentik OIDC on the same hostname.
* **Fail-closed external tenancy**: External OIDC callbacks refuse to create a `User` row when zero active Business Units match. Staff can still pre-stage `manual` memberships without Authentik overwriting them.
* **Decoupled schema migrations**: Running `prisma migrate deploy` in a dedicated `initContainer` (`SKIP_STARTUP_MIGRATIONS=true` on the API container) keeps Prisma CLI and migration tooling out of the production API image.

---

## Priority 1: Security and Authorization Hardening

These items carry direct production risk and require minimal infrastructure work.

### 1.1 Enforce Staff and Admin Guards Globally on Legacy Routes

**Problem**: The global `preHandler` hook in `apps/api/src/main.ts` verifies that a JWT signature is valid, then passes control to route handlers. Authorization checks (`user.external_user`, `user.isAdmin`, role permissions) are enforced ad hoc inside individual controllers. While `ticket.ts`, `storage.ts`, `clients.ts`, and `businessUnits.ts` now check external user boundaries, legacy controllers (`config.ts`, `webhooks.ts`, `queue.ts`, `data.ts`, `users.ts`, `roles.ts`, `notebook.ts`, `time.ts`) rely on the UI hiding navigation links. An authenticated external user with a valid Bearer token can invoke staff endpoints directly.

**Recommendation**: Add an explicit route-level access classification in Fastify (`public`, `portal`, `staff`, `admin`) enforced in `preHandler` by default, defaulting every unspecified `/api/v1/*` route to `staff` (`external_user === false`). Any endpoint that external users need must opt in explicitly as `portal`.

* **Trade-offs**:
  * **Default-deny middleware (recommended)**: Eliminates an entire class of IDOR and privilege escalation bugs with one small hook. Requires auditing every portal API call once so external users do not hit unexpected `403` responses.
  * **Per-controller checks (status quo)**: Easy to forget when adding new routes; guaranteed bit rot over time.

### 1.2 Remove Hardcoded Default Admin Bootstrap and Upstream Telemetry

**Problem**:
1. `apps/api/src/main.ts` automatically creates `admin@admin.com` with password `1234` whenever `adminCount === 0`, even when `LOCAL_LOGIN_ENABLED=false` and IAP is active. Leaving a known default credential in the startup path is a classic foot-gun.
2. `apps/api/src/lib/hog.ts` sends telemetry to `https://app.posthog.com` using an upstream hardcoded PostHog key on server startup.

**Recommendation**:
* Gate default admin creation behind an explicit `BOOTSTRAP_LOCAL_ADMIN=true` flag (disabled in production Helm values) and require a non-default password from a Kubernetes Secret when enabled.
* Remove `posthog-node` and `apps/api/src/lib/hog.ts` completely, cutting another outbound call and runtime dependency.

### 1.3 Tighten CORS and Session/JWT Hygiene

**Problem**:
* `apps/api/src/main.ts` configures `@fastify/cors` with `origin: "*"` while the `preHandler` accepts `session=` cookies alongside `Authorization: Bearer` headers.
* `apps/api/src/lib/jwt.ts` validates signatures only. Revoking a user's Business Unit membership or deactivating an account does not invalidate active JWTs until they expire, except on endpoints that re-query the database.

**Recommendation**:
* Restrict CORS `origin` to an explicit `CORS_ALLOWED_ORIGINS` list (derived from `urls.dashboard` and `urls.knowledgeBase` in Helm values).
* Set `SameSite=Lax`, `Secure`, and `HttpOnly` on auth cookies, or standardize strictly on `Authorization: Bearer` for XHR calls and short-lived signed URLs for file downloads.
* Keep access JWT lifetimes short (15 to 60 minutes) and add a lightweight server-side check (or short TTL in-memory/Redis cache) for user revocation and active BU status.

---

## Priority 2: Availability, Scaling, and Storage

### 2.1 Move Ticket Attachments from RWO PVC to Google Cloud Storage

**Problem**: `apps/api/src/controllers/storage.ts` writes ticket attachments to local disk (`/app/uploads`), backed by a `ReadWriteOnce` PVC (`standard-rwo`). Because two pods cannot mount the same RWO volume across nodes, the API Deployment is forced to `replicas: 1` with `strategy.type: Recreate`. Every API rollout tears down the running pod before starting the new one, producing brief `503` windows while the GKE NEG healthcheck reconverges.

**Recommendation**: Replace local filesystem storage with a `StorageProvider` interface backed by a private Google Cloud Storage (GCS) bucket accessed via GKE Workload Identity.

* **Options and trade-offs**:
  * **GCS + Workload Identity (recommended)**: Zero-downtime `RollingUpdate` deployments, horizontal scaling (`replicas >= 2`), built-in object durability and lifecycle policies, and no PVC backup babysitting. Moderate code effort in `storage.ts` (keep local disk as a dev fallback provider).
  * **Filestore (`ReadWriteMany` NFS PVC)**: Zero code changes to `storage.ts`, but expensive (minimum 1 TiB tier on GCP) and reintroduces POSIX file-locking quirks.
  * **Keep RWO PVC (status quo)**: Cheapest today, but permanently caps the API at 1 replica with deployment downtime.

### 2.2 Extract Email Ingestion Out of the API Event Loop

**Problem**: `apps/api/src/main.ts` runs `setInterval(() => getEmails(), 10000)` inside the HTTP server process (despite the comment claiming "every minute", it fires every 10 seconds). There is no in-process overlap guard and no distributed lock. Scaling the API to 2 replicas will cause duplicate IMAP polls and duplicate tickets. In addition, `ImapService` is hardcoded to IMAP, making it difficult to plug in Gmail API, Microsoft Graph, or webhook-based mail ingestion.

**Recommendation**:
1. Extract email polling into a standalone worker entrypoint (or Kubernetes `CronJob` using the existing API image with a dedicated command) controlled by a Postgres advisory lock (`pg_try_advisory_lock`) so only one poller runs at a time.
2. Define a small `EmailIngestionProvider` interface (`fetchMessages()`, `acknowledgeMessage()`) with `ImapProvider` as the first implementation. Future Gmail API or webhook adapters then plug in cleanly without touching ticket creation logic.

### 2.3 Standardize Health Probes and Observability

**Problem**:
* The API exposes only `GET /` returning `{ healthy: true }` without checking database reachability.
* Fastify sets `disableRequestLogging: true`, leaving the API silent on HTTP status codes, latencies, and 4xx/5xx error spikes.

**Recommendation**:
* Add standard endpoints on the API:
  * `/livez`: process liveness check (no external dependencies).
  * `/readyz`: readiness check verifying `prisma.$queryRaw` (`SELECT 1`) against Postgres.
  * `/healthz` (with optional `/healthz/shallow` and `/healthz/deep` companions): legacy/operator health status.
* Point Kubernetes `livenessProbe` to `/livez`, `readinessProbe` and GCP `HealthCheckPolicy` to `/readyz`.
* Enable structured JSON request logging (excluding `/livez`, `/readyz`, `/healthz` noise) so Cloud Logging captures latency, status codes, and correlation IDs automatically.

---

## Priority 3: Data Platform and Blast Radius Isolation

### 3.1 Decouple Postgres from the Shared Gitea StatefulSet

**Problem**: Pepperminto, Gitea, and Authentik all share a single-node Bitnami PostgreSQL StatefulSet (`gitea/postgresql-0`). That creates three operational hazards:
1. **Shared blast radius**: A Gitea chart upgrade, disk-full condition, or Postgres pod restart takes down Gitea, Authentik SSO, and Pepperminto simultaneously.
2. **FIPS surprises**: The Bitnami image runs OpenSSL in FIPS mode, which silently breaks standard Postgres functions like `md5()` (as encountered during the `0.3.0` migration).
3. **Backup and recovery posture**: There is no managed point-in-time recovery (PITR) or automated failover.

**Recommendation**:
* **For production**: Migrate to a shared or dedicated Cloud SQL for PostgreSQL instance (managed via Terraform) with automated daily backups, PITR, and private IP connectivity over VPC peering / PSC. Keep logical isolation via separate databases and least-privilege roles per application (`gitea`, `authentik`, `pepperminto`).
* **If staying in-cluster to control sandbox cost**: Replace the single Bitnami StatefulSet with CloudNativePG (CNPG) in a dedicated `data` namespace with continuous WAL archiving to GCS. That gives declarative failover, scheduled backups, and clean ownership boundaries without Cloud SQL's monthly floor.

---

## Priority 4: Deployment, IaC, and Build Hygiene

### 4.1 Eliminate Build-Time URL Baking in the Static Frontend

**Problem**: `apps/client/Dockerfile` bakes `BASE_URL`, `DASHBOARD_URL`, and `KNOWLEDGE_BASE_URL` into the Next.js static export at image build time. The container image is therefore coupled to a single domain (`tickets.barefootcoders.com`), and any environment change (staging, nip.io preview, custom domain cutover) forces a full rebuild.

**Recommendation**: Serve a tiny `/runtime-config.js` rendered at container startup by Nginx's `envsubst` template mechanism (which the container already uses for `nginx.conf.template`), exposing `window.__PEPPERMINTO_CONFIG__`. The client reads runtime config first and falls back to relative paths (`/api/v1`). One immutable client image can then deploy to any environment.

### 4.2 Consolidate GitOps and Declarative Infrastructure

**Problem**:
* The Helm chart currently lives outside Git in a sibling directory (`../bfc-apps/helm/pepperminto`), separate from both this repository and the Terraform in `../bfc-gitea`.
* The Authentik OIDC blueprint (`authentik-blueprint.yaml`) was applied imperatively via `ak shell`. If Authentik is rebuilt or its database restored, the blueprint will not auto-reconcile.
* Container builds and pushes are run manually with `podman` from a workstation.

**Recommendation**:
1. Commit the Helm chart (and Authentik blueprint ConfigMap) to a versioned Git repository (`bfc-apps` or a dedicated `infra` repo) so chart changes, image tags, and Terraform state are active, auditable, and verifiable.
2. Mount `authentik-blueprint.yaml` as a Kubernetes `ConfigMap` into Authentik's `/blueprints/custom/` directory so Authentik reconciles it declaratively on startup.
3. Add a CI pipeline (GitHub Actions or Cloud Build) that runs `pnpm --filter api test`, tests Prisma migrations against a real PostgreSQL container (catching SQL and FIPS incompatibilities before GKE), builds/pushes SemVer-tagged images, and scans images with Trivy.

### 4.3 Harden Kubernetes Pod Security and Network Boundaries

**Problem**:
* `pepperminto-api` runs as non-root `65532`, but lacks `readOnlyRootFilesystem: true`, `capabilities.drop: ["ALL"]`, and `seccompProfile: RuntimeDefault`.
* There are no Kubernetes `NetworkPolicy` resources in the `pepperminto` namespace. Any compromised pod can reach any cluster service.

**Recommendation**:
* Add restricted PodSecurityContext settings (`readOnlyRootFilesystem: true`, `capabilities.drop: ["ALL"]`, `seccompProfile: RuntimeDefault`) to `pepperminto`, `pepperminto-api`, and `pepperminto-kb` (mounting `emptyDir` on `/tmp` and `/var/cache/nginx` where needed).
* Add `NetworkPolicy` rules allowing `pepperminto-api` egress only to Postgres (`gitea` namespace port 5432), Authentik/OIDC HTTPS, SMTP/IMAP, and DNS.

### 4.4 Retire or Convert `apps/knowledge-base` to Static Export

**Problem**: While `apps/client` now ships as a 23.4 MB static Nginx container, `apps/knowledge-base` still runs as a full Next.js Node.js runtime container if enabled, duplicating memory and maintenance overhead.

**Recommendation**: If the public Knowledge Base is actively used, evaluate converting it to the same static export + `nginx:alpine-slim` pattern. If it is not needed, set `knowledgeBase.enabled: false` in production values to reclaim cluster resources.

---

## Priority 5: Codebase Maintainability and Test Coverage

### 5.1 Burn Down `//@ts-nocheck` and Add Real-DB Integration Tests

**Problem**:
* Multiple core API controllers (`apps/api/src/controllers/storage.ts`, `ticket.ts`, `clients.ts`) start with `//@ts-nocheck`. Type errors in Prisma queries and request handlers slip straight into production images.
* The test suite (`apps/api/test/`) currently has 23 unit tests covering pure helper logic (`auth-config`, `business-units`, `iap`). There are zero HTTP or database integration tests.

**Recommendation**:
* Add a Postgres-backed integration test target (using `podman` or a CI Postgres service container) that runs `prisma migrate deploy` and exercises the core security invariants end-to-end:
  * External user with 0 BUs is denied (`403`, no `User` row created).
  * External user in BU A can read/comment on BU A tickets and receives `403` on BU B tickets and staff endpoints.
  * Last active BU on a Client cannot be deleted or deactivated.
* Remove `//@ts-nocheck` incrementally starting with `auth.ts`, `businessUnits.ts`, `clients.ts`, `ticket.ts`, and `storage.ts`, and gate CI on `tsc --noEmit`.

---

## API Granularity and Boundary Strategy

Evaluating API granularity requires separating three distinct concerns: authorization scope, contract shape, and runtime service boundaries.

### 1. Authorization Granularity: Increase Immediately

`apps/api/src/lib/roles.ts` already implements `requirePermission(["resource::action"])`, and `UserBusinessUnit` models tenant boundaries, yet enforcement is inconsistent across controllers.

* **Target design**: Attach a declarative access policy to every route definition combining audience (`public`, `portal`, `staff`, `admin`), fine-grained action permission (`ticket::read`, `ticket::transfer`, `bu::manage`), and tenant scope (Business Unit check for `portal` routes). Any route missing a policy defaults to `staff`.
* **Payoff**: Prevents accidental privilege escalation on legacy routes and allows future BU-level roles (`bu_viewer`, `bu_member`, `bu_admin`) without rewriting controller logic.

### 2. Contract and Schema Granularity: Tighten Schemas Now, Version URLs Later

Most routes currently declare `additionalProperties: true` in Fastify schemas and accept `any` payloads. Startup logs emit 16 AJV `strictTypes` warnings, and broad Prisma `include`/`select` queries risk returning staff-only fields (internal notes, user flags, raw config) to portal clients.

* **Immediate work**: Replace `additionalProperties: true` with explicit request/response DTO schemas and separate staff vs external portal response shapes. Fastify compiles strict schemas into fast serializers and strips undeclared fields automatically.
* **URL discipline**: Current endpoints mix RPC-style verbs (`/api/v1/client/create`, `/api/v1/ticket/transfer/business-unit`) with RESTful resources (`/api/v1/business-units/:id/members`). While the API serves only the Pepperminto frontend, renaming `/api/v1` paths for REST purity is yak shaving. If external customers, automation scripts, or MCP servers need programmatic access, expose a clean, strictly typed `/api/v2` resource surface alongside `/api/v1` so the UI continues working untouched.

### 3. Service / Deployment Granularity: Keep the Modular Monolith, Split Only Async Workers

Splitting `auth`, `tenancy`, `tickets`, and `storage` into separate microservices adds network hops, distributed transaction complexity (such as atomic `Client` + `BusinessUnit` creation), and extra Helm/CI overhead for no proportional gain at this scale.

* **Keep synchronous HTTP in one deployable**: Organize `apps/api` into strict internal domain modules (`auth`, `tenancy`, `tickets`, `storage`, `notifications`) with explicit module boundaries and shared Postgres transactions.
* **Split on operational failure modes**: Move slow, retry-heavy, or polling workloads (email ingestion, outbound webhooks, SMTP/notification dispatch) into a dedicated worker entrypoint or Kubernetes `CronJob`. That keeps HTTP pods stateless, fast, and horizontally scalable.

---

## Recommended Roadmap

| Phase | Scope | Primary Outcome | Effort |
| :--- | :--- | :--- | :--- |
| **Phase 1: Security & Hygiene** | Default-deny `preHandler` route tiers, remove hardcoded admin & PostHog, restrict CORS, add `/livez` + `/readyz` + `/healthz` + request logging | Eliminates privilege escalation, default credential exposure, and blind spots in logs | 1 to 2 days |
| **Phase 2: Zero-Downtime & Scaling** | GCS attachment storage via Workload Identity, extract email poller to CronJob/worker with `EmailIngestionProvider` interface and Postgres advisory lock | Unlocks `RollingUpdate`, `replicas >= 2`, and pluggable non-IMAP mail ingestion | 3 to 5 days |
| **Phase 3: IaC & CI/CD** | Version Helm chart in Git, mount Authentik blueprint declaratively, runtime config for static client, CI migration + integration tests + Trivy scan | Reproducible deploys, catches migration bugs before GKE, environment-agnostic client image | 2 to 4 days |
| **Phase 4: Data Platform** | Migrate Postgres off shared `gitea/postgresql-0` to Cloud SQL or CloudNativePG with GCS WAL backups; add `NetworkPolicy` and `readOnlyRootFilesystem` | Isolates blast radius, establishes PITR backups, hardens cluster posture | 2 to 3 days |

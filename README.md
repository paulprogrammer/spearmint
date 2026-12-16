# Spearmint

Spearmint is a multi-tenant ticket management system and support portal built for cloud-native deployment on GKE. It started as a fork of [Pepperminto Enhanced](https://github.com/DelilahSaturn/pepperminto-enhanced) and diverged significantly to support Google Cloud IAP staff SSO, Authentik OIDC federation, Business Unit multi-tenancy, distroless runtime containers, and a Vite + React Router SPA frontend.

---

## Heritage and Lineage

Spearmint stands on the shoulders of three upstream open-source projects:

1. **[Peppermint.sh](https://peppermint.sh)** ([GitHub](https://github.com/Peppermint-Lab/peppermint)): The original open-source helpdesk and ticketing platform.
2. **[nulldoubt/pepperminto](https://github.com/nulldoubt/pepperminto)**: An early community fork that modernized the stack.
3. **[DelilahSaturn/pepperminto-enhanced](https://github.com/DelilahSaturn/pepperminto-enhanced)**: Rebuilt the project as a Turborepo + pnpm monorepo with a Fastify API, Prisma ORM, shadcn/ui dashboard, and separate public knowledge base.
4. **[paulprogrammer/spearmint](https://github.com/paulprogrammer/spearmint)**: Renamed to Spearmint once the authentication model, multi-tenant data schema, container architecture, and frontend toolchain diverged permanently from upstream.

---

## The Journey So Far

Spearmint evolved through a series of deliberate architectural refactors aimed at security, operational predictability, and fast inner-loop builds:

| Version | Milestone | Key Outcomes |
| :--- | :--- | :--- |
| **0.2.0 to 0.2.2** | Dual-Path Authentication | Added path-scoped Google Cloud IAP SSO (`/api/v1/auth/iap/*`) for `@barefootcoders.com` staff with on-demand admin provisioning, plus Authentik OIDC PKCE delegation for external users with local password login disabled (`LOCAL_LOGIN_ENABLED=false`). |
| **0.2.5** | Distroless & Static Split | Replaced the heavy combined container with a `gcr.io/distroless/nodejs22-debian12:nonroot` API (252 MB), a dedicated `prisma-migrate` initContainer, and a static `nginx:alpine-slim` frontend. Removed `@azure/identity` and unused API dependencies. |
| **0.3.0** | Business Unit Multi-Tenancy | Replaced 1-to-1 external-user clients with `Client (1) <- (*) BusinessUnit (*) <-> (*) User`. Enforced at least one active BU per Client, fail-closed OIDC denial for unmapped external users (refusing to create a `User` row), Authentik `bu:<slug>` group reconciliation alongside manual assignments, and BU-wide ticket/comment/attachment visibility. Fixed migration backfill for FIPS-mode PostgreSQL (`gen_random_uuid()` + `sha256()`). |
| **0.3.1** | Tripartite Health Probes | Added `/livez`, `/readyz` (PostgreSQL `SELECT 1` + uploads R/W check), `/healthz`, `/healthz/shallow`, and `/healthz/deep` across the Fastify API and Nginx frontend, wired into Kubernetes probes and GKE `HealthCheckPolicy`. |
| **0.4.0 to 0.4.3** | Vite 6 Migration & Cacheable Builders | Replaced Next.js 16 + Webpack (~2m 30s builds) with Vite 6 + React Router v7 (~5.5s local builds, 22.5 MB `nginx:alpine-slim` image, clean SPA fallback). Removed client-side PostHog, upgraded to `pnpm@10.34.10`, introduced `--target deps` cacheable builder images (~12s inner-loop container builds), and rebranded the application to Spearmint. |

---

## Current Architecture

```mermaid
flowchart LR
    Browsers["Staff & External Users"] --> GW["GKE Gateway (HTTPS)"]
    GW -->|"/api/v1/auth/iap/*"| IAP["Service: IAP Backend\n(Google-managed IAP)"]
    GW -->|"/api/v1/*"| API["Fastify API\n(Distroless Node 22)"]
    GW -->|"/"| Client["Vite SPA\n(nginx:alpine-slim, 22.5 MB)"]
    IAP --> API
    API --> PG[("PostgreSQL\n(Prisma ORM)")]
    API --> Uploads[("Uploads Volume")]
    Client -.->|"OIDC PKCE + bu:<slug>"| Authentik["Authentik IdP"]
```

### Monorepo Layout

* `apps/api`: Fastify API server, Prisma schema/migrations, IAP & OIDC auth, Business Unit access control, and Node unit test suite (`apps/api/test/`).
* `apps/client`: Vite 6 + React 19 + React Router v7 + Tailwind CSS v4 + shadcn/ui SPA served by `nginx:alpine-slim`.
* `apps/knowledge-base`: Public documentation frontend.

---

## Local Development

### Prerequisites

* Node.js 22+
* `pnpm@10.34.10` (`corepack enable`)
* PostgreSQL 15+
* Podman (for container builds)

### Setup and Run

```bash
pnpm install
pnpm --filter api test
pnpm --filter client build
pnpm dev
```

---

## Container Builds (Podman)

Both [apps/client/Dockerfile](apps/client/Dockerfile) and [apps/api/Dockerfile](apps/api/Dockerfile) expose a cacheable `--target deps` stage so inner-loop builds skip `pnpm install` unless `package.json` or `pnpm-lock.yaml` changes.

### Client (Vite SPA -> `nginx:alpine-slim`)

```bash
# Build local dependency cache once (or after lockfile changes)
podman build --platform linux/amd64 -f apps/client/Dockerfile --target deps \
  -t spearmint-client-builder:latest .

# Fast inner-loop build (~12s)
podman build --platform linux/amd64 -f apps/client/Dockerfile \
  --build-arg BUILDER_IMAGE=spearmint-client-builder:latest \
  --build-arg BASE_URL=https://tickets.barefootcoders.com \
  --build-arg DASHBOARD_URL=https://tickets.barefootcoders.com \
  --build-arg KNOWLEDGE_BASE_URL=https://kb.barefootcoders.com \
  -t spearmint-client:0.4.3 .
```

### API (Distroless Node 22 + Separate Migrate Image)

```bash
# Build local dependency cache once
podman build --platform linux/amd64 -f apps/api/Dockerfile --target deps \
  -t spearmint-api-builder:latest .

# Build distroless runtime and migration initContainer images
podman build --platform linux/amd64 -f apps/api/Dockerfile \
  --build-arg BUILDER_IMAGE=spearmint-api-builder:latest \
  -t spearmint-api:0.3.1 .

podman build --platform linux/amd64 -f apps/api/Dockerfile --target migrate \
  --build-arg BUILDER_IMAGE=spearmint-api-builder:latest \
  -t spearmint-migrate:0.3.1 .
```

---

## Planned Direction

Near-term architectural work focuses on:

1. **Authorization & Hygiene**: Default-deny route access policies across all legacy endpoints, removing default credential bootstrap and upstream API telemetry, and tightening CORS.
2. **Zero-Downtime & Scaling**: Moving ticket attachments to Google Cloud Storage via Workload Identity and extracting email ingestion into a standalone worker with a pluggable provider interface.
3. **Contract-First `/api/v2`**: Segregating `/api/v2/*` into bounded domains (`identity`, `tenancy`, `tickets`, `storage`, `knowledge`, `integrations`) backed by strict OpenAPI 3.1 contracts.

---

## License

Spearmint is licensed under the GNU Affero General Public License v3.0 (AGPLv3), carrying forward the license of its upstream ancestors. See [LICENSE](LICENSE) for full terms.

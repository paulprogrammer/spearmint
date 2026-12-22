# Spearmint

Spearmint is a multi-tenant ticket management system, knowledge base, and support portal built for cloud-native deployment on GKE. It started as a fork of [Pepperminto Enhanced](https://github.com/DelilahSaturn/pepperminto-enhanced) and diverged into a contract-first `/api/v2` microservice suite paired with an immutable Vite + React 19 SPA behind an Nginx BFF reverse proxy.

---

## Heritage and Lineage

1. **[Peppermint.sh](https://peppermint.sh)** ([GitHub](https://github.com/Peppermint-Lab/peppermint)): Original open-source helpdesk and ticketing platform.
2. **[nulldoubt/pepperminto](https://github.com/nulldoubt/pepperminto)**: Community fork modernizing the stack.
3. **[DelilahSaturn/pepperminto-enhanced](https://github.com/DelilahSaturn/pepperminto-enhanced)**: Rebuilt as a Turborepo + pnpm monorepo with shadcn/ui and Prisma.
4. **[paulprogrammer/spearmint](https://github.com/paulprogrammer/spearmint)**: Renamed to Spearmint once the authentication model, multi-tenant Business Unit schema, `/api/v2` bounded-domain microservices, and Vite SPA diverged permanently from upstream.

---

## The Journey So Far

| Version | Milestone | Key Outcomes |
| :--- | :--- | :--- |
| **0.6.3** | Zero-Pod CDN Frontend & Direct Cookie Auth | Added native HttpOnly `session` cookie authentication directly in `services/common/spearmint_common.llm` across all 7 `/api/v2` services (enabling zero-pod `GFE -> Cloud CDN -> GCS bucket` static hosting); added 13-cell direct cookie auth E2E verification (640 total truth-table cells) and declarative CDN deployment guide (`deploy/cdn/README.md`). |
| **0.6.2** | Estate-Wide Context, Policy Hardening & 627-Cell Truth-Table E2E | Added `viewContext` and tenant/BU scoping headers across `tickets` (`0.1.7`) and `knowledge` (`0.1.6`); closed requester-email BU-transfer bypass and enforced `CustomDomain.surface` on public routes; standardized canonical `400`/`404`/`405` HTTP responses; added 627-cell cartesian positive + negative API E2E suite (`services/test_visibility_and_estate_e2e.py`). |
| **0.6.1** | Shared v2 Service Common Module & pnpm 12 | Extracted shared `auth_user`, `require_role`, `ProblemDetails`, and health probes into `services/common/spearmint_common.llm` across all 7 microservices (-775 net lines); aligned cross-service E2E with Prisma migrations; upgraded `pnpm` to `12.30.1`. |
| **0.6.0** | Frontend Hardening, HttpOnly BFF & Portable E2E | Moved browser auth to HttpOnly `session` cookies translated to upstream Bearer headers by Nginx; consolidated `localStorage` into `usePersistedState` + `FeatureFlagsProvider`; broke down `TicketDetails`; purged 17 dead files, Turborepo/Next.js leftovers, and unused deps; added ESLint guardrails, OpenAPI TS codegen, Vitest + Testing Library, containerized Playwright E2E, and GitHub Actions CI. |
| **0.5.0 – 0.5.7** | Contract-First `/api/v2` Microservices | Decomposed the backend into 7 bounded-domain `llmlang` services (`identity`, `tenancy`, `tickets`, `storage`, `knowledge`, `integrations`, `admin`) backed by strict OpenAPI 3.1.0 contracts in `packages/contracts`. |
| **0.4.0 – 0.4.4** | Vite 6 Migration & Immutable Runtime Config | Replaced Next.js with Vite 6 + React Router v7 (~3s builds, `nginx:alpine-slim` image). Served environment config via `/runtime-config.js` at container startup instead of baking URLs at build time. |
| **0.3.0 – 0.3.1** | Business Unit Multi-Tenancy & Health Probes | Implemented `Client (1) <- (*) BusinessUnit (*) <-> (*) User` fail-closed tenancy with Authentik `bu:<slug>` reconciliation and tripartite `/livez`, `/readyz`, `/healthz` (`/shallow`, `/deep`) probes. |
| **0.2.0 – 0.2.5** | Dual-Path SSO & Distroless Split | Added Google Cloud IAP staff SSO and Authentik OIDC federation with local password login disabled. Split into non-root runtime containers and a dedicated `prisma-migrate` initContainer. |

---

## Current Architecture

```mermaid
flowchart LR
    Browsers["Staff & External Users"] --> GW["GKE Gateway (HTTPS / HSTS / CSP)"]
    GW --> Client["spearmint-client (nginx:alpine-slim)\nStatic Vite SPA + BFF Reverse Proxy"]
    Client -->|"/api/v2/identity/*"| Identity["identity (3004)"]
    Client -->|"/api/v2/tenancy/*"| Tenancy["tenancy (3002)"]
    Client -->|"/api/v2/tickets/*"| Tickets["tickets (3005)"]
    Client -->|"/api/v2/storage/*"| Storage["storage (3003)"]
    Client -->|"/api/v2/knowledge/*"| Knowledge["knowledge (3006)"]
    Client -->|"/api/v2/integrations/*"| Integrations["integrations (3007)"]
    Client -->|"/api/v2/admin/*"| Admin["admin (3008)"]
    Identity & Tenancy & Tickets & Storage & Knowledge & Integrations & Admin --> PG[("PostgreSQL 17\n(Prisma Migrations)")]
    Client -.->|"OIDC PKCE + bu:<slug>"| IdP["Authentik / OIDC IdP"]
```

### Authentication Model (HttpOnly Cookie BFF)

- **Browser -> Nginx (`spearmint-client`)**: Authentication uses only the `HttpOnly; Secure; SameSite=Lax` `session` cookie issued by `services/identity` on IAP login or OIDC callback. JavaScript never reads, writes, or stores JWTs (`localStorage` and `document.cookie` session access are banned by ESLint).
- **Nginx -> `/api/v2/*` Microservices**: [apps/client/nginx.conf.template](apps/client/nginx.conf.template) (and the dev proxy in [apps/client/vite.config.ts](apps/client/vite.config.ts)) translates `$cookie_session` into `Authorization: Bearer $cookie_session` for upstream services, while passing explicit `Authorization` headers through unchanged for API/CLI callers.
- **Ingress-Managed Headers**: HSTS and CSP are managed at the edge ingress/gateway layer, not hardcoded inside the SPA container.

### Monorepo Layout

* [apps/client](apps/client/README.md): Vite 6 + React 19 + React Router v7 + Tailwind CSS + shadcn/ui SPA served by `nginx:alpine-slim`, plus Vitest unit/component tests and containerized Playwright E2E tests.
* `packages/contracts`: OpenAPI 3.1.0 domain contracts (`v2/domains/*.yaml`), validator (`scripts/validate.mjs`), and generated TypeScript definitions (`generated/v2.d.ts`).
* `packages/db`: Prisma schema, migrations, and standalone `spearmint-migrate` container image.
* `services/*`: Bounded-domain `/api/v2` microservices (`admin`, `identity`, `integrations`, `knowledge`, `storage`, `tenancy`, `tickets`), each with its own README, Dockerfile, and real-container `test_e2e.py`.

---

## Local Development & Verification

### Prerequisites

* Node.js 22+
* `pnpm@12.30.1` (`corepack enable`)
* `yq` (for OpenAPI contract validation)
* Podman (for container builds and full-stack E2E suites)

### Fast Inner-Loop Checks (mirrored in CI)

```bash
pnpm install

# OpenAPI 3.1.0 contract validation & generated TS type freshness
pnpm --filter @spearmint/contracts validate
pnpm --filter @spearmint/contracts check:types

# Client ESLint guardrails, TypeScript check, Vitest unit/component tests, and production build
pnpm --filter client lint
pnpm --filter client typecheck
pnpm --filter client test
pnpm --filter client build
```

### Container Builds (Podman)

[apps/client/Dockerfile](apps/client/Dockerfile) exposes a cacheable `--target deps` stage and reads environment URLs at runtime via `/runtime-config.js` (no URLs baked at build time):

```bash
# Build immutable client image
podman build -f apps/client/Dockerfile -t localhost/spearmint-client:0.6.3 .

# Build portable Playwright E2E runner image
podman build -f apps/client/e2e/Dockerfile -t localhost/spearmint-playwright:0.1.0 apps/client/e2e
```

### Full-Stack End-to-End Suites

```bash
# Containerized Playwright E2E (OIDC login -> HttpOnly cookie -> portal ticket/comment -> logout -> public surfaces)
python3 apps/client/e2e/run_e2e.py

# Full-stack runtime-config, health probe, tenant/BU segregation, and admin governance E2E
python3 apps/client/test_e2e.py

# Cross-service security & scoping E2E
python3 services/test_cross_service_e2e.py
```

---

## CI/CD

[.github/workflows/ci.yml](.github/workflows/ci.yml) gates every push to `main` and pull request on:

1. **Contracts**: `validate` + `check:types` (ensures `generated/v2.d.ts` never drifts from `v2/openapi.yaml`).
2. **Client**: `lint`, `typecheck`, `test` (Vitest + Testing Library), and `build`.
3. **Containers**: Build verification for both `apps/client/Dockerfile` and `apps/client/e2e/Dockerfile`.

---

## License

Spearmint is licensed under the GNU Affero General Public License v3.0 (AGPLv3), carrying forward the license of its upstream ancestors. See [LICENSE](LICENSE) for full terms.

# Spearmint

[![CI](https://github.com/paulprogrammer/spearmint/actions/workflows/ci.yml/badge.svg)](https://github.com/paulprogrammer/spearmint/actions/workflows/ci.yml)
[![Release](https://img.shields.io/badge/release-v0.6.3-0f766e?style=flat-square)](https://github.com/paulprogrammer/spearmint/releases/tag/v0.6.3)
[![License: AGPLv3](https://img.shields.io/badge/license-AGPLv3-blue?style=flat-square)](LICENSE)
[![llmlang Adopted](https://img.shields.io/badge/llmlang-v2.0.3%20adopted-14b8a6?style=flat-square&logo=llvm&logoColor=white)](https://github.com/paulprogrammer/llmlang)
[![Backend 100% llmlang](https://img.shields.io/badge/backend-100%25%20llmlang%20(7%20services)-0d9488?style=flat-square)](https://github.com/paulprogrammer/llmlang)
[![FROM scratch](https://img.shields.io/badge/containers-FROM%20scratch%20(~13MB)-0f766e?style=flat-square)]()
[![Zero Backend node_modules](https://img.shields.io/badge/backend%20node__modules-0%20bytes-16a34a?style=flat-square)]()
[![OpenAPI 3.1.0](https://img.shields.io/badge/OpenAPI-3.1.0%20contract--first-6ba539?style=flat-square&logo=openapiinitiative&logoColor=white)](packages/contracts/v2/openapi.yaml)
[![RFC 9457](https://img.shields.io/badge/errors-RFC%209457%20problem%2Bjson-8b5cf6?style=flat-square)]()
[![React 19](https://img.shields.io/badge/React-19-61dafb?style=flat-square&logo=react&logoColor=black)]()
[![Vite 6](https://img.shields.io/badge/Vite-6-646cff?style=flat-square&logo=vite&logoColor=white)]()
[![PostgreSQL 17](https://img.shields.io/badge/PostgreSQL-17-4169e1?style=flat-square&logo=postgresql&logoColor=white)]()
[![Prisma 7](https://img.shields.io/badge/Prisma-7%20migrations%20only-2d3748?style=flat-square&logo=prisma&logoColor=white)]()
[![pnpm 12](https://img.shields.io/badge/pnpm-12.30.1-f69220?style=flat-square&logo=pnpm&logoColor=white)]()
[![Podman](https://img.shields.io/badge/built%20with-Podman-892ca0?style=flat-square&logo=podman&logoColor=white)]()
[![Vitest](https://img.shields.io/badge/Vitest-30%2F30%20passing-6e9f18?style=flat-square&logo=vitest&logoColor=white)]()
[![Playwright](https://img.shields.io/badge/Playwright-containerized%20E2E-2ead33?style=flat-square&logo=playwright&logoColor=white)]()
[![Truth Table E2E](https://img.shields.io/badge/truth--table%20E2E-640%20cells%20verified-22c55e?style=flat-square)](services/test_visibility_and_estate_e2e.py)
[![Zero-Pod CDN](https://img.shields.io/badge/zero--pod%20frontend-GFE%20%E2%86%92%20CDN%20%E2%86%92%20GCS-4285f4?style=flat-square&logo=googlecloud&logoColor=white)](deploy/cdn/README.md)
[![Auth](https://img.shields.io/badge/auth-IAP%20%2B%20OIDC%20%2B%20HttpOnly%20Cookie-6366f1?style=flat-square)]()
[![Local Passwords](https://img.shields.io/badge/local%20passwords-permanently%20disabled-dc2626?style=flat-square)]()
[![Tenant Isolation](https://img.shields.io/badge/cross--tenant%20leaks-404%20not%20found-16a34a?style=flat-square)]()
[![Intra-Tenant BU](https://img.shields.io/badge/wrong--BU%20access-403%20forbidden-0284c7?style=flat-square)]()
[![Health Probes](https://img.shields.io/badge/probes-livez%20%7C%20readyz%20%7C%20healthz-0ea5e9?style=flat-square)]()
[![Non-Root](https://img.shields.io/badge/root%20containers-0%20(uid%2065532)-059669?style=flat-square)]()
[![Next.js Evicted](https://img.shields.io/badge/Next.js-evicted-ef4444?style=flat-square)]()
[![Turborepo Purged](https://img.shields.io/badge/Turborepo-purged-f97316?style=flat-square)]()
[![BlockNote Reaped](https://img.shields.io/badge/BlockNote---106%20packages-eab308?style=flat-square)]()
[![YAML Colons](https://img.shields.io/badge/YAML%20colons-quoted%20now-f59e0b?style=flat-square)]()
[![Screaming Ticket Queues](https://img.shields.io/badge/screaming%20ticket%20queues-contained-b91c1c?style=flat-square)]()
[![BOFH Excuse Engine](https://img.shields.io/badge/BOFH%20excuse%20engine-standby-7c3aed?style=flat-square)]()
[![Cargo Culting](https://img.shields.io/badge/cargo%20culting-0%25-15803d?style=flat-square)]()
[![Foot-Guns](https://img.shields.io/badge/foot--guns-safety%20on-d97706?style=flat-square)]()
[![Bit Rot](https://img.shields.io/badge/bit%20rot-actively%20reaped-0891b2?style=flat-square)]()
[![Yak Shaving](https://img.shields.io/badge/yak%20shaving-complete-a855f7?style=flat-square)]()
[![Sniff Test](https://img.shields.io/badge/sniff%20test-passed-16a34a?style=flat-square)]()
[![/dev/null](https://img.shields.io/badge/%2Fdev%2Fnull-hungry-334155?style=flat-square)]()
[![VAX Approved](https://img.shields.io/badge/VAX%20approved-probably-64748b?style=flat-square)]()
[![Usenet](https://img.shields.io/badge/Usenet-alt.sysadmin.recovery-475569?style=flat-square)]()
[![Magnetic Tape](https://img.shields.io/badge/magnetic%20tape-not%20required-0f172a?style=flat-square)]()
[![Corporate Synergy](https://img.shields.io/badge/corporate%20synergy-0%25-dc2626?style=flat-square)]()
[![Too Many Badges](https://img.shields.io/badge/badges-comically%20excessive-ec4899?style=flat-square)]()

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

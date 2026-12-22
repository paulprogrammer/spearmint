# Spearmint Client (`apps/client`)

Vite 6 + React 19 + React Router v7 + Tailwind CSS + shadcn/ui single-page application, served by `nginx:alpine-slim` with runtime configuration injection (`/runtime-config.js`) and an HttpOnly-cookie BFF proxy for `/api/v2/*`.

---

## Architecture Boundaries

- **Auth & HTTP (`lib/auth.ts`, `lib/v2-api.ts`)**: All authenticated calls go through `authFetch` (raw `Response`) or `v2Fetch` / `v2Json` (throws `ApiError` with RFC 9457 `ProblemDetails` typed from `@spearmint/contracts/v2`). Requests send `credentials: "include"` and `X-Requested-With: fetch`; JavaScript never reads or stores session JWTs.
- **BFF Cookie Translation (`nginx.conf.template`, `vite.config.ts`)**: Nginx (production) and the Vite dev proxy (local) translate the HttpOnly `session` cookie into `Authorization: Bearer <token>` for upstream `/api/v2/*` services while preserving explicit `Authorization` headers for API/CLI callers.
- **Session State (`store/session.tsx`, `lib/profile.ts`, `lib/use-optional-session.ts`)**: Backed by TanStack React Query (`30s` background refresh + window focus). Transient 5xx/network blips keep the active session; `401`/`403` and `no_business_unit` redirect to `/auth/login`.
- **Browser Storage (`lib/persisted-state.ts`, `lib/flags.ts`, `store/flags.tsx`)**: All `localStorage` access is isolated in `usePersistedState` under the `pepperminto:v1:*` namespace. Feature flags are managed centrally through `FeatureFlagsProvider` / `useFlags()`.
- **Ticket Details (`components/TicketDetails/`)**: Decomposed into pure logic (`api.ts`, `timeline.ts`, `utils.ts`, `types.ts`, `constants.ts`), hooks (`useTicketDetail.ts`, `usePendingFiles.ts`), and focused view components (`TicketHeader`, `TicketQuickActions`, `TicketActivity`, `MessageList`, `CommentComposer`, `TicketSidebar`, `AttachmentList`, `AttachmentPreview`).
- **Deployment Security Headers**: HSTS and CSP are managed at the edge ingress/gateway layer, not baked into the SPA container.

---

## ESLint Guardrails

[eslint.config.mjs](eslint.config.mjs) enforces architectural boundaries as build-blocking errors:

- No `document.cookie` anywhere.
- No `cookies-next` imports.
- No direct `localStorage` or `sessionStorage` outside `lib/persisted-state.ts`.
- No manual `Authorization` header construction anywhere.
- No bare `fetch()` outside `lib/auth.ts` and explicitly unauthenticated public surfaces (`store/brand.tsx`, `pages/auth/**`, `pages/kb/**`, `pages/public-tickets/**`).

---

## Scripts & Testing

```bash
# Fast local checks
pnpm lint        # ESLint architectural guardrails
pnpm typecheck   # tsc --noEmit (against generated @spearmint/contracts/v2 types)
pnpm test        # Vitest + jsdom + Testing Library unit & component suites
pnpm build       # Production Vite bundle -> dist/
pnpm dev         # Local dev server on :3002 with cookie-to-Bearer proxy
```

### Containerized Playwright E2E (`e2e/`)

Playwright runs inside a portable container (`mcr.microsoft.com/playwright:v1.52.0-noble`) with zero host browser dependencies:

```bash
# Build images (from repo root)
podman build -f apps/client/Dockerfile -t localhost/spearmint-client:0.5.8 .
podman build -f apps/client/e2e/Dockerfile -t localhost/spearmint-playwright:0.1.0 apps/client/e2e

# Spin up Postgres + 7 v2 services + mock OIDC IdP + client and run all Playwright specs
python3 apps/client/e2e/run_e2e.py

# Or run the Playwright container against any existing Spearmint URL
podman run --rm --network=host -e E2E_BASE_URL=http://127.0.0.1:3000 localhost/spearmint-playwright:0.1.0
```

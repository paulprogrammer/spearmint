# Zero-Pod Static Frontend Deployment (GFE -> Cloud CDN -> GCS Bucket)

Spearmint's frontend (`apps/client`) is a pure static Vite + React SPA. All 7 `/api/v2` microservices natively authenticate browser requests directly from the HttpOnly `session` cookie (`services/common/spearmint_common.llm`), so no Nginx BFF pod is required in production.

## Architecture

```
Browser (Provider Host or Tenant CNAME)
  -> Google Front End (GFE / Global External Application Load Balancer)
       ├── /api/v2/identity/*     -> GKE NEG: spearmint-identity (no cache)
       ├── /api/v2/tenancy/*      -> GKE NEG: spearmint-tenancy (no cache)
       ├── /api/v2/tickets*       -> GKE NEG: spearmint-tickets (no cache)
       ├── /api/v2/storage/*      -> GKE NEG: spearmint-storage (no cache)
       ├── /api/v2/knowledge/*    -> GKE NEG: spearmint-knowledge (no cache)
       ├── /api/v2/integrations/* -> GKE NEG: spearmint-integrations (no cache)
       ├── /api/v2/admin/*        -> GKE NEG: spearmint-admin (provider host ONLY)
       └── /*                     -> Cloud CDN -> GCS Backend Bucket (dist/)
```

## 1. Build Static Bundle

```bash
pnpm --filter client build
```

This produces `apps/client/dist/` containing `index.html` and content-hashed immutable assets under `dist/assets/`.

## 2. Upload to GCS with Split Cache-Control Headers

Upload immutable hashed assets with a 1-year cache TTL, and keep `index.html` and `runtime-config.js` uncached (`no-store`) so releases and per-environment config take effect immediately:

```bash
# Immutable hashed bundles (1 year)
gcloud storage rsync --recursive --delete-unmatched-destination-objects \
  --cache-control="public, max-age=31536000, immutable" \
  apps/client/dist/assets "gs://${STATIC_BUCKET}/assets"

# SPA entrypoint (never cached)
gcloud storage cp \
  --cache-control="no-store, no-cache, must-revalidate" \
  apps/client/dist/index.html "gs://${STATIC_BUCKET}/index.html"

# Per-environment runtime config (never cached)
cat <<EOF | gcloud storage cp --content-type="application/javascript" \
  --cache-control="no-store, no-cache, must-revalidate" \
  - "gs://${STATIC_BUCKET}/runtime-config.js"
window.__SPEARMINT_CONFIG__ = {
  BASE_URL: "${BASE_URL}",
  DASHBOARD_URL: "${DASHBOARD_URL}",
  KNOWLEDGE_BASE_URL: "${KNOWLEDGE_BASE_URL}",
  API_BASE_URL: ""
};
EOF
```

Configure the bucket website settings for SPA fallback:

```bash
gcloud storage buckets update "gs://${STATIC_BUCKET}" \
  --web-main-page-suffix=index.html \
  --web-error-page=index.html
```

## 3. GFE / URLMap Security & Caching Invariants

1. **Same-Origin Routing**: Route `/api/v2/*` and `/*` through the same GFE Load Balancer / Gateway so `SameSite=Lax` HttpOnly `session` cookies flow directly to the `/api/v2` services with zero CORS preflights.
2. **Preserve `Host` / `X-Forwarded-Host`**: Forward the original client `Host` header unchanged to `tenancy`, `tickets`, and `knowledge` for white-label tenant CNAME resolution (`acme.example`, `beta.example`).
3. **Host-Partitioned Cache Keys (if caching public APIs)**: The static SPA bundle in GCS is tenant-agnostic and safe to cache globally across all CNAMEs. Do **not** enable Cloud CDN on `/api/v2/*` unless `includeHost: true` is enforced in the cache key policy; otherwise Tenant A's public KB or public tickets would leak onto Tenant B's CNAME.
4. **Restrict `/api/v2/admin/*` to Provider Host**: Attach `/api/v2/admin/*` only to the provider ops host matcher in your URLMap / `HTTPRoute`, never to wildcard tenant CNAME matchers.

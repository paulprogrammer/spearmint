# Spearmint Tenancy Service (`/api/v2/tenancy`)

First `/api/v2` domain microservice implemented in `llmlang`, conforming to [tenancy.yaml](../../packages/contracts/v2/domains/tenancy.yaml).

## Implemented Surface (16 Routes)

* **Tripartite Health Probes** (`x-access: public`): `GET /livez`, `GET /readyz`, `GET /healthz`, `GET /healthz/shallow`, `GET /healthz/deep`
* **Clients**:
  * `GET /api/v2/tenancy/clients` (`staff`)
  * `POST /api/v2/tenancy/clients` (`admin`, atomic `pg` transaction creating Client + initial active Business Unit)
  * `GET /api/v2/tenancy/clients/:cid` (`staff`)
  * `PATCH /api/v2/tenancy/clients/:cid` (`admin`)
  * `DELETE /api/v2/tenancy/clients/:cid` (`admin`)
* **Business Units**:
  * `GET /api/v2/tenancy/clients/:cid/business-units` (`staff`)
  * `POST /api/v2/tenancy/clients/:cid/business-units` (`admin`)
  * `PATCH /api/v2/tenancy/business-units/:buid` (`admin`, `409 Conflict` guard against deactivating last active BU)
  * `DELETE /api/v2/tenancy/business-units/:buid` (`admin`, `409 Conflict` guard against deleting last active BU)
* **Memberships**:
  * `POST /api/v2/tenancy/business-units/:buid/members` (`admin`, supports existing `userId` or pre-staging by `email` with `source='manual'`)
  * `DELETE /api/v2/tenancy/business-units/:buid/members/:uid` (`admin`)

## Runtime Environment Variables

| Variable | Required | Purpose |
| :--- | :--- | :--- |
| `TENANCY_PORT` | Yes | Listen port (default `3002` in container) |
| `DATABASE_URL` | Yes | PostgreSQL connection URL (shared with Spearmint schema) |
| `IAP_AUDIENCE` | IAP mode | Expected Google Cloud IAP JWT audience |
| `OIDC_ISSUER` | OIDC mode | Authentik OIDC issuer URL for Bearer JWT verification |
| `OIDC_AUDIENCE` | OIDC mode | Expected OIDC audience (`client_id`) |

## Local Compilation & Linking (llmlang v1.1.1+)

With `llmlang` v1.1.1+, the GitHub release tarball bundles the prebuilt runtime (`libllm_rt.a`, `libllm_components.a`) and `lib/*.llmi` interfaces, and `pg`/`fetch` are pure Rust over OpenSSL 3 — no `cargo`, `rust`, `libpq-dev`, or `libcurl-dev` required.

Compile to native ELF object:

```bash
/path/to/llmlang/llm-clang -c -I /path/to/llmlang/lib services/tenancy/tenancy.llm -o services/tenancy/bin/tenancy.o
```

Full native link (requires OpenSSL 3 dev headers and `clang`):

```bash
/path/to/llmlang/llm-clang -I /path/to/llmlang/lib services/tenancy/tenancy.llm -o services/tenancy/bin/spearmint-tenancy
```

Sanitizer build (ASan + LeakSanitizer + UBSan; requires a source checkout of `llmlang` to build sanitized runtime objects):

```bash
/path/to/llmlang/llm-clang --sanitize -I /path/to/llmlang/lib services/tenancy/tenancy.llm -o services/tenancy/bin/spearmint-tenancy-san
```

For minimal distroless container images (~7 shared libraries: OpenSSL + libc), build the self-contained builder image (fetches the prebuilt `llmlang` `v1.1.1` GitHub release from `paulprogrammer/llmlang`) and then build the service image via [Dockerfile](Dockerfile):

```bash
podman build --platform linux/amd64 -f services/Dockerfile.llmlang-builder -t localhost/llmlang-builder:1.1.1 .
podman build --platform linux/amd64 -f services/tenancy/Dockerfile -t localhost/spearmint-tenancy:0.1.7 .
```

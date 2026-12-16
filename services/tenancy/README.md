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

## Local Compilation Check

Compile to native ELF object (no host `libpq-dev` required):

```bash
/path/to/llmlang/llm-clang -c -I /path/to/llmlang/lib services/tenancy/tenancy.llm -o services/tenancy/bin/tenancy.o
```

Full native link requires `libpq-dev` and `libssl-dev` (via `pkg-config --exists libpq`) or the multi-stage [Dockerfile](Dockerfile).

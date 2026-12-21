# Spearmint Storage Service (`/api/v2/storage`)

BU-scoped ticket attachment microservice implemented in `llmlang` (v0.6.2+), conforming to [storage.yaml](../../packages/contracts/v2/domains/storage.yaml). Abstracts local filesystem (`file://`) and Google Cloud Storage (`gs://`) backends via `llmlang`'s `store` and `store_gcs` components.

## Implemented Surface (9 Routes)

* **Tripartite Health Probes** (`x-access: public`): `GET /livez`, `GET /readyz`, `GET /healthz`, `GET /healthz/shallow`, `GET /healthz/deep` (`/readyz` and `/healthz/deep` verify both PostgreSQL and `STORAGE_URL`)
* **Ticket Attachments**:
  * `GET /api/v2/storage/tickets/:tid/files` (`portal`, BU-scoped for external users)
  * `POST /api/v2/storage/tickets/:tid/files` (`portal`, streaming `multipart` upload -> atomic `pg` transaction + object store write)
  * `GET /api/v2/storage/files/:fid/download` (`portal`, binary stream or `302` redirect to 5-minute V4 signed GCS URL when `STORAGE_REDIRECT_SIGNED_URL=1`)
  * `DELETE /api/v2/storage/files/:fid` (`staff`, deletes DB row and backing object atomically)

## Runtime Environment Variables

| Variable | Required | Purpose |
| :--- | :--- | :--- |
| `STORAGE_PORT` | Yes | Listen port (default `3003` in container) |
| `DATABASE_URL` | Yes | PostgreSQL connection URL (shared with Spearmint schema) |
| `STORAGE_URL` | Yes | Object store URL: `gs://<bucket>[/<prefix>]` or `file:///path/to/dir` |
| `STORAGE_REDIRECT_SIGNED_URL` | Optional | Set to `1` to `302`-redirect downloads to a 300s V4 signed GCS URL (falls back to streaming if unsupported, e.g. `file://` or metadata creds) |
| `STORE_GCS_ENDPOINT` | Optional | Override GCS API endpoint (e.g. `http://fake-gcs-server:4443` for local tests) |
| `GOOGLE_APPLICATION_CREDENTIALS` | Optional | Service account JSON key path for `gs://` (defaults to GCE/GKE Workload Identity metadata server) |
| `LLM_SPOOL_DIR` | Optional | `0700` spool directory for streaming multipart uploads (default `/var/spool/spearmint` in container) |
| `LLM_HTTP_MAX_BODY` | Optional | Max upload body size in bytes (default 10 MiB) |
| `IAP_AUDIENCE` | IAP mode | Expected Google Cloud IAP JWT audience |
| `OIDC_ISSUER` | OIDC mode | Authentik OIDC issuer URL for Bearer JWT verification |
| `OIDC_AUDIENCE` | OIDC mode | Expected OIDC audience (`client_id`) |

## Container Build (`llmlang` v0.6.3+)

```bash
podman build --platform linux/amd64 -f services/Dockerfile.llmlang-builder -t localhost/llmlang-builder:0.6.3 .
podman build --platform linux/amd64 -f services/storage/Dockerfile -t localhost/spearmint-storage:0.1.1 .
```

## Dual-Backend Test Suite (`file://` and `gs://`)

Run the full contract test suite against both the local `file://` backend and `gs://` (via `fake-gcs-server`):

```bash
python3 services/storage/test_e2e.py                    # both file:// and gs://
python3 -m unittest services/storage/test_e2e.py -k File  # file:// pathway only
python3 -m unittest services/storage/test_e2e.py -k Gcs   # gs:// pathway only
```

# Spearmint Platform Admin Control Plane Service (`/api/v2/admin`)

Platform-operator-only control plane implemented in `llmlang` (v2.0.3+), conforming to [admin.yaml](../../packages/contracts/v2/domains/admin.yaml).

## Implemented Surface (11 Routes)

* **Tripartite Health Probes** (`x-access: public`): `GET /livez`, `GET /readyz`, `GET /healthz`, `GET /healthz/shallow`, `GET /healthz/deep`
* **Global Platform Configuration** (`admin`):
  * `GET /api/v2/admin/platform` (default brand fallback, canonical `cnameTarget`, browser OTEL passthrough settings, read-only IaC IdP discovery)
  * `PATCH /api/v2/admin/platform`
* **Approved Connector Catalog** (`admin`):
  * `GET /api/v2/admin/connectors`
  * `POST /api/v2/admin/connectors`
  * `PATCH /api/v2/admin/connectors/:cid`
  * `DELETE /api/v2/admin/connectors/:cid`

## Container Build & E2E Tests

```bash
podman build --platform linux/amd64 -f services/Dockerfile.llmlang-builder -t localhost/llmlang-builder:2.0.3 .
podman build --platform linux/amd64 -f services/admin/Dockerfile -t localhost/spearmint-admin:0.1.0 .
python3 services/admin/test_e2e.py
```

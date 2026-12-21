# Spearmint Knowledge Service (`/api/v2/knowledge`)

Public/internal Knowledge Base articles and per-user staff notebooks implemented in `llmlang` (v0.7.0+), conforming to [knowledge.yaml](../../packages/contracts/v2/domains/knowledge.yaml).

## Implemented Surface (13 Routes)

* **Tripartite Health Probes** (`x-access: public`): `GET /livez`, `GET /readyz`, `GET /healthz`, `GET /healthz/shallow`, `GET /healthz/deep`
* **Public Knowledge Base** (`x-access: public`, strictly `published = true`):
  * `GET /api/v2/knowledge/public/articles`
  * `GET /api/v2/knowledge/public/articles/:slug`
* **Staff Articles**:
  * `GET /api/v2/knowledge/articles` (`staff`, includes drafts)
  * `POST /api/v2/knowledge/articles` (`staff`)
  * `PATCH /api/v2/knowledge/articles/:aid` (`staff`)
  * `DELETE /api/v2/knowledge/articles/:aid` (`admin`)
* **Staff Notebooks** (`staff`, strictly scoped to caller's `userId`):
  * `GET /api/v2/knowledge/notebooks`
  * `POST /api/v2/knowledge/notebooks`

## Container Build & E2E Tests

```bash
podman build --platform linux/amd64 -f services/Dockerfile.llmlang-builder -t localhost/llmlang-builder:0.7.0 .
podman build --platform linux/amd64 -f services/knowledge/Dockerfile -t localhost/spearmint-knowledge:0.1.0 .
python3 services/knowledge/test_e2e.py
```

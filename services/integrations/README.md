# Spearmint Integrations Service (`/api/v2/integrations`)

Pluggable inbound email sources, outbound webhooks, and per-user in-app notifications implemented in `llmlang` (v1.1.1+), conforming to [integrations.yaml](../../packages/contracts/v2/domains/integrations.yaml).

## Implemented Surface (13 Routes)

* **Tripartite Health Probes** (`x-access: public`): `GET /livez`, `GET /readyz`, `GET /healthz`, `GET /healthz/shallow`, `GET /healthz/deep`
* **Email Ingestion Sources** (`admin`):
  * `GET /api/v2/integrations/email-sources`
  * `POST /api/v2/integrations/email-sources` (`imap`, `gmail_api`, `ms_graph`, `inbound_webhook`)
  * `POST /api/v2/integrations/email-sources/:sid/poll` (`202 Accepted` + updates `lastPolledAt`)
* **Outbound Webhooks** (`admin`):
  * `GET /api/v2/integrations/webhooks`
  * `POST /api/v2/integrations/webhooks`
  * `DELETE /api/v2/integrations/webhooks/:wid`
* **Caller In-App Notifications** (`portal`, strictly scoped to caller's `userId`; cross-user IDs return `404`):
  * `GET /api/v2/integrations/notifications`
  * `POST /api/v2/integrations/notifications/:nid/read`

## Container Build & E2E Tests

```bash
podman build --platform linux/amd64 -f services/Dockerfile.llmlang-builder -t localhost/llmlang-builder:1.1.1 .
podman build --platform linux/amd64 -f services/integrations/Dockerfile -t localhost/spearmint-integrations:0.1.3 .
python3 services/integrations/test_e2e.py
```

# Spearmint Tickets Service (`/api/v2/tickets`)

Ticket lifecycle, Business Unit transfer, comments, time tracking, and strictly segregated staff vs portal DTOs implemented in `llmlang` (v0.6.3+), conforming to [tickets.yaml](../../packages/contracts/v2/domains/tickets.yaml).

## Implemented Surface (19 Routes)

* **Tripartite Health Probes** (`x-access: public`): `GET /livez`, `GET /readyz`, `GET /healthz`, `GET /healthz/shallow`, `GET /healthz/deep`
* **Staff Tickets**:
  * `GET /api/v2/tickets` (`staff`)
  * `POST /api/v2/tickets` (`staff`, auto-derives `clientId` from `businessUnitId` and stores email threading IDs)
  * `GET /api/v2/tickets/metrics` (`staff`, open / closed / unassigned counts)
  * `GET /api/v2/tickets/by-message/:mid` (`staff`, RFC 5322 Message-ID lookup)
  * `GET /api/v2/tickets/:tid` (`staff`, full `StaffTicket` including public + internal comments)
  * `PATCH /api/v2/tickets/:tid` (`staff`)
  * `DELETE /api/v2/tickets/:tid` (`admin`)
  * `PUT /api/v2/tickets/:tid/business-unit` (`staff`, atomically updates `businessUnitId` and `clientId`)
  * `POST /api/v2/tickets/:tid/comments` (`staff`, public or internal comments)
  * `POST /api/v2/tickets/:tid/time-entries` (`staff`, logs minutes into `TimeTracking`)
* **Portal Tickets** (`portal`, strict `PortalTicket` DTO — never leaks internal comments; cross-tenant → `404`, same-tenant different-BU → `403`):
  * `GET /api/v2/tickets/portal`
  * `POST /api/v2/tickets/portal`
  * `GET /api/v2/tickets/portal/:tid`
  * `POST /api/v2/tickets/portal/:tid/comments`

## Container Build & E2E Tests

```bash
podman build --platform linux/amd64 -f services/Dockerfile.llmlang-builder -t localhost/llmlang-builder:0.6.3 .
podman build --platform linux/amd64 -f services/tickets/Dockerfile -t localhost/spearmint-tickets:0.1.0 .
python3 services/tickets/test_e2e.py
```

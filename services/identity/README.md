# Spearmint Identity Service (`/api/v2/identity`)

Authentication, session issuance, user profile, user directory, and RBAC role microservice implemented in `llmlang` (v1.1.1+), conforming to [identity.yaml](../../packages/contracts/v2/domains/identity.yaml).

## Implemented Surface (18 Routes)

* **Tripartite Health Probes** (`x-access: public`): `GET /livez`, `GET /readyz`, `GET /healthz`, `GET /healthz/shallow`, `GET /healthz/deep`
* **Auth**:
  * `GET /api/v2/identity/auth/config` (`public`, auth provider discovery)
  * `GET /api/v2/identity/auth/iap/login` (`public` + IAP ES256 verification, allowed-domain check, on-demand staff provisioning, RS256 session cookie + `302` redirect)
  * `POST /api/v2/identity/auth/oidc/callback` (`public`, PKCE authorization code exchange, `id_token` verification, fail-closed `bu:<slug>` reconciliation preserving `manual` memberships, `403 no_business_unit` when unassigned)
  * `POST /api/v2/identity/auth/logout` (`portal`, clears `session` cookie -> `204`)
* **Profile**:
  * `GET /api/v2/identity/profile` (`portal`, caller profile + active Business Units + role names)
  * `PATCH /api/v2/identity/profile` (`portal`, update name, language, and notification flags)
* **Users**:
  * `GET /api/v2/identity/users` (`staff`)
  * `GET /api/v2/identity/users/:uid` (`staff`)
  * `PATCH /api/v2/identity/users/:uid` (`admin`, atomic update of `name`, `isAdmin`, and `_RoleToUser` `roleIds`)
* **Roles**:
  * `GET /api/v2/identity/roles` (`staff`)
  * `POST /api/v2/identity/roles` (`admin`)
  * `PATCH /api/v2/identity/roles/:rid` (`admin`)
  * `DELETE /api/v2/identity/roles/:rid` (`admin`, `409 Conflict` guard against deleting `isDefault = true` roles)

## Runtime Environment Variables

| Variable | Required | Purpose |
| :--- | :--- | :--- |
| `IDENTITY_PORT` | Yes | Listen port (default `3004` in container) |
| `DATABASE_URL` | Yes | PostgreSQL connection URL (shared with Spearmint schema) |
| `IAP_ENABLED` | Optional | `"true"` to enable Google Cloud IAP login |
| `IAP_AUDIENCE` | IAP mode | Expected Google Cloud IAP JWT audience |
| `IAP_ALLOWED_DOMAINS` | IAP mode | Comma-separated allowed staff domains (default `barefootcoders.com`) |
| `IAP_LOGIN_URL` | Optional | Discovery URL (default `/api/v2/identity/auth/iap/login`) |
| `DASHBOARD_URL` | Optional | Redirect target after IAP login (default `/`) |
| `OIDC_ENABLED` | Optional | `"true"` to enable Authentik OIDC discovery |
| `OIDC_ISSUER` | OIDC mode | Authentik OIDC issuer URL (for discovery + `id_token` / Bearer verification) |
| `OIDC_AUDIENCE` | OIDC mode | Expected OIDC `client_id` / audience |
| `OIDC_TOKEN_URL` | OIDC mode | OIDC token endpoint URL for PKCE code exchange |
| `OIDC_REDIRECT_URI` | OIDC mode | Registered OIDC callback redirect URI |
| `OIDC_CLIENT_SECRET` | Optional | Client secret if confidential OIDC client |
| `OIDC_AUTHORIZATION_URL` | Optional | Authorization URL exposed by `/auth/config` |
| `OIDC_BUTTON_LABEL` | Optional | Button label exposed by `/auth/config` (default `Sign in with SSO`) |
| `OIDC_BU_GROUP_PREFIX` | Optional | Group prefix mapped to Business Unit slugs (default `bu:`) |
| `LOCAL_LOGIN_ENABLED` | Optional | `"true"` to advertise local login in `/auth/config` (default `false`) |
| `SESSION_SIGNING_KEY_FILE` | Optional | Path to RSA PEM private key for RS256 session JWT signing |
| `SESSION_SIGNING_KEY_PEM` | Optional | Inline RSA PEM private key (used if `SESSION_SIGNING_KEY_FILE` unset) |
| `SESSION_SIGNING_KID` | Optional | `kid` header for minted RS256 session JWTs (default `spearmint-session-1`) |

## Container Build & E2E Tests

```bash
podman build --platform linux/amd64 -f services/Dockerfile.llmlang-builder -t localhost/llmlang-builder:1.1.1 .
podman build --platform linux/amd64 -f services/identity/Dockerfile -t localhost/spearmint-identity:0.1.2 .
python3 services/identity/test_e2e.py
```

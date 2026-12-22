-- Idempotent declarative local development seed for Spearmint v2

INSERT INTO "PlatformConfig" ("id", "defaultSiteName", "defaultTitle", "defaultSubtitle", "cnameTarget", "createdAt", "updatedAt")
VALUES (
  'default',
  'Spearmint Support',
  'Provider Operations & Support',
  'Multi-tenant helpdesk and knowledge platform.',
  'localhost',
  CURRENT_TIMESTAMP,
  CURRENT_TIMESTAMP
) ON CONFLICT ("id") DO NOTHING;

INSERT INTO "ApprovedConnector" ("id", "channel", "provider", "displayName", "enabled", "createdAt", "updatedAt")
VALUES
  ('conn-sendgrid', 'email', 'sendgrid', 'SendGrid Mail', true, CURRENT_TIMESTAMP, CURRENT_TIMESTAMP),
  ('conn-twilio', 'sms', 'twilio', 'Twilio SMS', true, CURRENT_TIMESTAMP, CURRENT_TIMESTAMP)
ON CONFLICT ("id") DO NOTHING;

-- Internal Provider Staff / Admin
INSERT INTO "User" ("id", "name", "email", "isAdmin", "external_user", "firstLogin", "createdAt", "updatedAt")
VALUES
  ('u-admin', 'Platform Admin', 'admin@barefootcoders.com', true, false, false, CURRENT_TIMESTAMP, CURRENT_TIMESTAMP),
  ('u-staff', 'Support Staff', 'staff@barefootcoders.com', false, false, false, CURRENT_TIMESTAMP, CURRENT_TIMESTAMP)
ON CONFLICT ("email") DO NOTHING;

-- Tenants (Clients)
INSERT INTO "Client" ("id", "name", "email", "contactName", "active", "createdAt", "updatedAt")
VALUES
  ('c-acme', 'Acme Corp', 'it@acme.com', 'Acme IT', true, CURRENT_TIMESTAMP, CURRENT_TIMESTAMP),
  ('c-beta', 'Beta LLC', 'sec@beta.io', 'Beta Security', true, CURRENT_TIMESTAMP, CURRENT_TIMESTAMP),
  ('c-sandbox', 'Sandbox Tenant', 'sandbox@example.com', 'Sandbox', true, CURRENT_TIMESTAMP, CURRENT_TIMESTAMP)
ON CONFLICT ("id") DO NOTHING;

-- Business Units
INSERT INTO "BusinessUnit" ("id", "clientId", "name", "slug", "active", "createdAt", "updatedAt")
VALUES
  ('bu-acme-eng', 'c-acme', 'Engineering', 'acme-eng', true, CURRENT_TIMESTAMP, CURRENT_TIMESTAMP),
  ('bu-acme-ops', 'c-acme', 'Operations', 'acme-ops', true, CURRENT_TIMESTAMP, CURRENT_TIMESTAMP),
  ('bu-beta-sec', 'c-beta', 'Security', 'beta-sec', true, CURRENT_TIMESTAMP, CURRENT_TIMESTAMP),
  ('bu-sandbox', 'c-sandbox', 'General', 'sandbox', true, CURRENT_TIMESTAMP, CURRENT_TIMESTAMP)
ON CONFLICT ("id") DO NOTHING;

-- White-Label Client Brands
INSERT INTO "ClientBrand" (
  "id", "clientId", "siteName", "title", "subtitle", "primaryColor", "accentColor", "createdAt", "updatedAt"
) VALUES
  ('br-acme', 'c-acme', 'Acme Support Center', 'Acme Help Desk', 'Acme-branded guides and public ticket tracker.', '#1d4ed8', '#3b82f6', CURRENT_TIMESTAMP, CURRENT_TIMESTAMP),
  ('br-beta', 'c-beta', 'Beta Security Portal', 'Beta Help Center', 'Beta LLC security documentation and status.', '#7c3aed', '#a78bfa', CURRENT_TIMESTAMP, CURRENT_TIMESTAMP)
ON CONFLICT ("clientId") DO NOTHING;

-- Verified CNAME Custom Domains (*.localhost resolves to 127.0.0.1 automatically)
INSERT INTO "CustomDomain" (
  "id", "clientId", "defaultBusinessUnitId", "hostname", "surface", "status", "verificationToken", "verifiedBy", "verifiedAt", "createdAt", "updatedAt"
) VALUES
  ('dom-acme', 'c-acme', 'bu-acme-eng', 'acme.localhost', 'both', 'active', 'dev-acme-tok', 'admin_override', CURRENT_TIMESTAMP, CURRENT_TIMESTAMP, CURRENT_TIMESTAMP),
  ('dom-beta', 'c-beta', 'bu-beta-sec', 'beta.localhost', 'both', 'active', 'dev-beta-tok', 'admin_override', CURRENT_TIMESTAMP, CURRENT_TIMESTAMP, CURRENT_TIMESTAMP)
ON CONFLICT ("hostname") DO NOTHING;

-- Tenant-Segregated Knowledge Base Articles (note same slug across Acme & Beta!)
INSERT INTO "knowledgeBase" (
  "id", "clientId", "title", "slug", "content", "tags", "author", "public", "createdAt", "updatedAt"
) VALUES
  ('kb-acme-1', 'c-acme', 'Acme VPN & SSO Getting Started', 'getting-started', 'Connect to Acme WireGuard VPN and sign in via SSO.', ARRAY['vpn','sso'], 'Platform Admin', true, CURRENT_TIMESTAMP, CURRENT_TIMESTAMP),
  ('kb-acme-2', 'c-acme', 'Acme Internal Runbook (Draft)', 'internal-runbook', 'Draft internal escalation steps for Acme.', ARRAY['internal'], 'Platform Admin', false, CURRENT_TIMESTAMP, CURRENT_TIMESTAMP),
  ('kb-beta-1', 'c-beta', 'Beta SOC2 Compliance Guide', 'getting-started', 'Beta LLC exclusive compliance & audit checklist.', ARRAY['soc2','security'], 'Platform Admin', true, CURRENT_TIMESTAMP, CURRENT_TIMESTAMP)
ON CONFLICT ("id") DO NOTHING;

-- Sample Public & Private Tickets
INSERT INTO "Ticket" (
  "id", "title", "detail", "priority", "isComplete", "hidden", "public", "fromImap", "name", "email", "clientId", "businessUnitId", "createdAt", "updatedAt"
) VALUES
  ('t-acme-pub', 'Acme API Latency Investigation', 'Tracking elevated p95 latency in us-central1.', 'high', false, false, true, false, 'Alice Acme', 'alice@acme.com', 'c-acme', 'bu-acme-eng', CURRENT_TIMESTAMP, CURRENT_TIMESTAMP),
  ('t-acme-priv', 'Acme Private Billing Inquiry', 'Confidential invoice adjustment.', 'normal', false, false, false, false, 'Alice Acme', 'alice@acme.com', 'c-acme', 'bu-acme-eng', CURRENT_TIMESTAMP, CURRENT_TIMESTAMP),
  ('t-beta-pub', 'Beta Scheduled Maintenance Window', 'Key rotation window Sunday 02:00 UTC.', 'low', false, false, true, false, 'Bob Beta', 'bob@beta.io', 'c-beta', 'bu-beta-sec', CURRENT_TIMESTAMP, CURRENT_TIMESTAMP)
ON CONFLICT ("id") DO NOTHING;

INSERT INTO "Comment" ("id", "text", "public", "reply", "userId", "ticketId", "createdAt")
VALUES
  ('cm-acme-1', 'Mitigation deployed; monitoring p95 recovery.', true, false, 'u-staff', 't-acme-pub', CURRENT_TIMESTAMP),
  ('cm-acme-2', 'INTERNAL: root cause was connection pool saturation.', false, false, 'u-staff', 't-acme-pub', CURRENT_TIMESTAMP)
ON CONFLICT ("id") DO NOTHING;

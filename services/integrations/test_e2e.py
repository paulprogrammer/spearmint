#!/usr/bin/env python3
"""Positive & negative integration test suite for Spearmint Integrations (/api/v2/integrations).

Spins up Postgres + IAP JWKS mock + localhost/spearmint-integrations:0.1.1 and tests
all 13 routes in packages/contracts/v2/domains/integrations.yaml:
  - Positive: admin email-source CRUD + 202 poll, admin webhook CRUD, portal notifications
    listing (with unreadCount) and mark-read.
  - Negative: unauthenticated 401, non-admin staff & external 403 on email-sources & webhooks,
    invalid provider/url/event 400, unknown IDs 404, and cross-user notification isolation (404).
"""

import base64
import http.server
import json
import os
import shutil
import socket
import subprocess
import tempfile
import threading
import time
import unittest
import urllib.error
import urllib.request

IMAGE = os.environ.get("INTEGRATIONS_IMAGE", "localhost/spearmint-integrations:0.1.3")
WORKER_TOKEN = "e2e-outbox-worker-secret"
PG_IMAGE = os.environ.get("PG_IMAGE", "docker.io/library/postgres:17-alpine")
IAP_AUD = "/projects/12345/global/backendServices/spearmint"
IAP_KID = "int-iap-ec-1"


def b64u(data: bytes) -> str:
    return base64.urlsafe_b64encode(data).rstrip(b"=").decode("ascii")


def free_port() -> int:
    with socket.socket() as s:
        s.bind(("127.0.0.1", 0))
        return s.getsockname()[1]


def generate_es256_key(tmpdir: str):
    pem_path = os.path.join(tmpdir, "iap_ec.pem")
    subprocess.run(
        ["openssl", "ecparam", "-name", "prime256v1", "-genkey", "-noout", "-out", pem_path],
        check=True,
        stdout=subprocess.DEVNULL,
        stderr=subprocess.DEVNULL,
    )
    out = subprocess.check_output(["openssl", "ec", "-in", pem_path, "-text", "-noout"], text=True, stderr=subprocess.DEVNULL)
    pub_hex = []
    in_pub = False
    for line in out.splitlines():
        if line.strip().startswith("pub:"):
            in_pub = True
            continue
        if in_pub:
            if line.startswith("        ") or line.startswith("    "):
                pub_hex.append(line.strip().replace(":", ""))
            else:
                break
    pub_bytes = bytes.fromhex("".join(pub_hex))
    x, y = pub_bytes[1:33], pub_bytes[33:65]
    return pem_path, {"keys": [{"kty": "EC", "crv": "P-256", "alg": "ES256", "use": "sig", "kid": IAP_KID, "x": b64u(x), "y": b64u(y)}]}


def der_sig_to_raw_p256(der: bytes) -> bytes:
    idx = 2
    r_len = der[idx + 1]
    r = der[idx + 2 : idx + 2 + r_len]
    idx = idx + 2 + r_len
    s_len = der[idx + 1]
    s = der[idx + 2 : idx + 2 + s_len]
    return r[-32:].rjust(32, b"\x00") + s[-32:].rjust(32, b"\x00")


def sign_iap(pem_path: str, email: str) -> dict:
    now = int(time.time())
    hdr = b64u(json.dumps({"alg": "ES256", "typ": "JWT", "kid": IAP_KID}, separators=(",", ":")).encode())
    payload = b64u(
        json.dumps(
            {"iss": "https://cloud.google.com/iap", "aud": IAP_AUD, "sub": f"iap:{email}", "email": email, "iat": now - 5, "exp": now + 300},
            separators=(",", ":"),
        ).encode()
    )
    proc = subprocess.run(["openssl", "dgst", "-sha256", "-sign", pem_path], input=f"{hdr}.{payload}".encode("ascii"), stdout=subprocess.PIPE, stderr=subprocess.PIPE, check=True)
    return {"x-goog-iap-jwt-assertion": f"{hdr}.{payload}.{b64u(der_sig_to_raw_p256(proc.stdout))}"}


def start_jwks_server(jwks: dict):
    body = json.dumps(jwks).encode()

    class Handler(http.server.BaseHTTPRequestHandler):
        def do_GET(self):
            if self.path == "/jwks.json":
                self.send_response(200)
                self.send_header("Content-Type", "application/json")
                self.send_header("Cache-Control", "max-age=300")
                self.send_header("Content-Length", str(len(body)))
                self.end_headers()
                self.wfile.write(body)
            else:
                self.send_response(404)
                self.end_headers()

        def log_message(self, fmt, *args):
            pass

    srv = http.server.ThreadingHTTPServer(("127.0.0.1", 0), Handler)
    threading.Thread(target=srv.serve_forever, daemon=True).start()
    return srv, srv.server_address[1]


def http_req(url: str, method="GET", headers=None, data=None):
    r = urllib.request.Request(url, method=method, headers=headers or {}, data=data)
    try:
        with urllib.request.urlopen(r, timeout=10) as resp:
            return resp.status, dict(resp.headers), resp.read()
    except urllib.error.HTTPError as e:
        with e:
            return e.code, dict(e.headers), e.read()


def wait_tcp(host: str, port: int, timeout: float = 20.0):
    deadline = time.time() + timeout
    while time.time() < deadline:
        try:
            with socket.create_connection((host, port), timeout=0.3):
                return
        except OSError:
            time.sleep(0.1)
    raise RuntimeError(f"Timed out waiting for {host}:{port}")


SCHEMA_SQL = """
CREATE TABLE "User" (
  "id" TEXT PRIMARY KEY,
  "createdAt" TIMESTAMP(3) NOT NULL DEFAULT CURRENT_TIMESTAMP,
  "updatedAt" TIMESTAMP(3) NOT NULL DEFAULT CURRENT_TIMESTAMP,
  "name" TEXT NOT NULL,
  "email" TEXT NOT NULL UNIQUE,
  "isAdmin" BOOLEAN NOT NULL DEFAULT false,
  "external_user" BOOLEAN NOT NULL DEFAULT false
);
CREATE TABLE "EmailQueue" (
  "id" TEXT PRIMARY KEY,
  "createdAt" TIMESTAMP(3) NOT NULL DEFAULT CURRENT_TIMESTAMP,
  "updatedAt" TIMESTAMP(3) NOT NULL DEFAULT CURRENT_TIMESTAMP,
  "name" TEXT NOT NULL,
  "username" TEXT NOT NULL DEFAULT '',
  "password" TEXT,
  "hostname" TEXT NOT NULL DEFAULT '',
  "tls" BOOLEAN NOT NULL DEFAULT true,
  "active" BOOLEAN NOT NULL DEFAULT true,
  "teams" JSONB,
  "serviceType" TEXT NOT NULL DEFAULT 'imap'
);
CREATE TYPE "Hook" AS ENUM ('ticket_created', 'ticket_status_changed', 'ticket_comment_added', 'ticket_transferred');
CREATE TABLE "Webhooks" (
  "id" TEXT PRIMARY KEY,
  "createdAt" TIMESTAMP(3) NOT NULL DEFAULT CURRENT_TIMESTAMP,
  "updatedAt" TIMESTAMP(3) NOT NULL DEFAULT CURRENT_TIMESTAMP,
  "name" TEXT NOT NULL,
  "url" TEXT NOT NULL,
  "type" "Hook" NOT NULL,
  "active" BOOLEAN NOT NULL DEFAULT true,
  "secret" TEXT,
  "createdBy" TEXT NOT NULL
);
CREATE TABLE "notifications" (
  "id" TEXT PRIMARY KEY,
  "createdAt" TIMESTAMP(3) NOT NULL DEFAULT CURRENT_TIMESTAMP,
  "updatedAt" TIMESTAMP(3) NOT NULL DEFAULT CURRENT_TIMESTAMP,
  "read" BOOLEAN NOT NULL DEFAULT false,
  "text" TEXT NOT NULL,
  "userId" TEXT NOT NULL REFERENCES "User"("id") ON DELETE CASCADE,
  "ticketId" TEXT
);

CREATE TYPE "OutboxStatus" AS ENUM ('pending', 'leased', 'delivered', 'failed', 'dead_letter');
CREATE TABLE "Client" (
  "id" TEXT PRIMARY KEY,
  "name" TEXT NOT NULL
);
CREATE TABLE "BusinessUnit" (
  "id" TEXT PRIMARY KEY,
  "clientId" TEXT NOT NULL REFERENCES "Client"("id") ON DELETE CASCADE,
  "name" TEXT NOT NULL,
  "slug" TEXT NOT NULL UNIQUE,
  "active" BOOLEAN NOT NULL DEFAULT true
);
CREATE TABLE "UserBusinessUnit" (
  "userId" TEXT NOT NULL REFERENCES "User"("id") ON DELETE CASCADE,
  "businessUnitId" TEXT NOT NULL REFERENCES "BusinessUnit"("id") ON DELETE CASCADE,
  PRIMARY KEY ("userId", "businessUnitId")
);
CREATE TABLE "ApprovedConnector" (
  "id" TEXT PRIMARY KEY,
  "channel" TEXT NOT NULL,
  "provider" TEXT NOT NULL,
  "displayName" TEXT NOT NULL,
  "enabled" BOOLEAN NOT NULL DEFAULT true,
  UNIQUE ("channel", "provider")
);
CREATE TABLE "MessageChannelRoute" (
  "id" TEXT PRIMARY KEY,
  "createdAt" TIMESTAMP(3) NOT NULL DEFAULT CURRENT_TIMESTAMP,
  "updatedAt" TIMESTAMP(3) NOT NULL DEFAULT CURRENT_TIMESTAMP,
  "clientId" TEXT REFERENCES "Client"("id") ON DELETE CASCADE,
  "channel" TEXT NOT NULL,
  "provider" TEXT NOT NULL,
  "providerConfig" JSONB NOT NULL DEFAULT '{}'::jsonb,
  "priority" INTEGER NOT NULL DEFAULT 100,
  "active" BOOLEAN NOT NULL DEFAULT true
);
CREATE TABLE "OutboundMessage" (
  "id" TEXT PRIMARY KEY,
  "createdAt" TIMESTAMP(3) NOT NULL DEFAULT CURRENT_TIMESTAMP,
  "updatedAt" TIMESTAMP(3) NOT NULL DEFAULT CURRENT_TIMESTAMP,
  "clientId" TEXT REFERENCES "Client"("id") ON DELETE SET NULL,
  "channel" TEXT NOT NULL,
  "eventType" TEXT NOT NULL,
  "recipient" TEXT NOT NULL,
  "templateKey" TEXT NOT NULL,
  "payload" JSONB NOT NULL DEFAULT '{}'::jsonb,
  "status" "OutboxStatus" NOT NULL DEFAULT 'pending',
  "attempts" INTEGER NOT NULL DEFAULT 0,
  "maxAttempts" INTEGER NOT NULL DEFAULT 2,
  "nextAttemptAt" TIMESTAMP(3) NOT NULL DEFAULT CURRENT_TIMESTAMP,
  "lockedBy" TEXT,
  "lockedUntil" TIMESTAMP(3),
  "deliveredAt" TIMESTAMP(3),
  "providerMsgId" TEXT,
  "lastError" TEXT,
  "idempotencyKey" TEXT UNIQUE,
  "traceparent" TEXT
);

INSERT INTO "User" ("id", "name", "email", "isAdmin", "external_user") VALUES
  ('u-admin', 'Admin', 'admin@barefootcoders.com', true, false),
  ('u-staff', 'Staff', 'staff@barefootcoders.com', false, false),
  ('u-alice', 'Alice', 'alice@acme.com', false, true),
  ('u-bob', 'Bob', 'bob@beta.com', false, true);

INSERT INTO "Client" ("id", "name") VALUES ('c-acme', 'Acme Corp'), ('c-beta', 'Beta LLC');
INSERT INTO "BusinessUnit" ("id", "clientId", "name", "slug", "active") VALUES ('bu-acme', 'c-acme', 'Eng', 'acme-eng', true);
INSERT INTO "UserBusinessUnit" ("userId", "businessUnitId") VALUES ('u-alice', 'bu-acme');
INSERT INTO "ApprovedConnector" ("id", "channel", "provider", "displayName", "enabled") VALUES
  ('conn-mailgun', 'email', 'mailgun', 'Mailgun', true),
  ('conn-twilio', 'sms', 'twilio', 'Twilio SMS', true);
INSERT INTO "OutboundMessage" ("id", "clientId", "channel", "eventType", "recipient", "templateKey", "payload", "traceparent") VALUES
  ('msg-acme-1', 'c-acme', 'email', 'ticket_created', 'alice@acme.com', 'ticket_created', '{"ticketId":"t-101"}'::jsonb, '00-4bf92f3577b34da6a3ce929d0e0e4736-00f067aa0ba902b7-01');

INSERT INTO "notifications" ("id", "text", "read", "userId", "ticketId") VALUES
  ('n-alice-1', 'Ticket #101 updated', false, 'u-alice', 't-101'),
  ('n-alice-2', 'Ticket #102 resolved', true, 'u-alice', 't-102'),
  ('n-bob-1', 'Beta secret notification', false, 'u-bob', 't-201');
"""


class IntegrationsServiceE2ETests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.tmpdir = tempfile.mkdtemp(prefix="spearmint-int-e2e-")
        cls.pem_path, jwks = generate_es256_key(cls.tmpdir)
        cls.jwks_srv, cls.jwks_port = start_jwks_server(jwks)

        cls.pg_port = free_port()
        cls.pg_cid = subprocess.check_output(
            [
                "podman", "run", "-d", "--rm", "--network", "host",
                "-e", "POSTGRES_PASSWORD=testpass",
                "-e", "POSTGRES_DB=spearmint",
                PG_IMAGE, "-c", f"port={cls.pg_port}", "-c", "listen_addresses=127.0.0.1",
            ],
            text=True,
        ).strip()
        wait_tcp("127.0.0.1", cls.pg_port)
        for _ in range(30):
            if subprocess.run(["podman", "exec", cls.pg_cid, "pg_isready", "-h", "127.0.0.1", "-p", str(cls.pg_port), "-U", "postgres"], stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL).returncode == 0:
                break
            time.sleep(0.2)
        subprocess.run(
            ["podman", "exec", "-i", cls.pg_cid, "psql", "-h", "127.0.0.1", "-p", str(cls.pg_port), "-U", "postgres", "-d", "spearmint", "-v", "ON_ERROR_STOP=1"],
            input=SCHEMA_SQL,
            text=True,
            check=True,
            stdout=subprocess.DEVNULL,
        )

        cls.svc_port = free_port()
        cls.svc_cid = subprocess.check_output(
            [
                "podman", "run", "-d", "--rm", "--network", "host",
                "-e", f"INTEGRATIONS_PORT={cls.svc_port}",
                "-e", f"DATABASE_URL=postgresql://postgres:testpass@127.0.0.1:{cls.pg_port}/spearmint",
                "-e", f"IAP_AUDIENCE={IAP_AUD}",
                "-e", f"JOSE_IAP_JWKS_URL=http://127.0.0.1:{cls.jwks_port}/jwks.json",
                "-e", "JOSE_ALLOW_INSECURE_HTTP=1",
                "-e", "LLM_FETCH_ALLOW_PRIVATE_NET=1",
                "-e", f"OUTBOX_WORKER_TOKEN={WORKER_TOKEN}",
                IMAGE,
            ],
            text=True,
        ).strip()
        wait_tcp("127.0.0.1", cls.svc_port)
        cls.base = f"http://127.0.0.1:{cls.svc_port}"
        cls.tok_admin = sign_iap(cls.pem_path, "admin@barefootcoders.com")
        cls.tok_staff = sign_iap(cls.pem_path, "staff@barefootcoders.com")
        cls.tok_alice = sign_iap(cls.pem_path, "alice@acme.com")
        cls.tok_bob = sign_iap(cls.pem_path, "bob@beta.com")

    @classmethod
    def tearDownClass(cls):
        subprocess.run(["podman", "stop", "-t", "2", cls.svc_cid], check=False, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
        subprocess.run(["podman", "stop", "-t", "2", cls.pg_cid], check=False, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
        cls.jwks_srv.shutdown()
        cls.jwks_srv.server_close()
        shutil.rmtree(cls.tmpdir, ignore_errors=True)

    def test_01_health_and_negative_auth_gates(self):
        for path in ("/livez", "/readyz", "/healthz", "/healthz/shallow", "/healthz/deep"):
            st, _, body = http_req(self.base + path)
            self.assertEqual(st, 200)
            self.assertTrue(json.loads(body)["healthy"])

        # Unauthenticated -> 401
        self.assertEqual(http_req(f"{self.base}/api/v2/integrations/email-sources")[0], 401)
        self.assertEqual(http_req(f"{self.base}/api/v2/integrations/webhooks")[0], 401)
        self.assertEqual(http_req(f"{self.base}/api/v2/integrations/notifications")[0], 401)

        # Non-admin staff and external users -> 403 on admin-only email-sources & webhooks
        for tok in (self.tok_staff, self.tok_alice):
            self.assertEqual(http_req(f"{self.base}/api/v2/integrations/email-sources", headers=tok)[0], 403)
            self.assertEqual(http_req(f"{self.base}/api/v2/integrations/webhooks", headers=tok)[0], 403)

    def test_02_email_sources_positive_and_negative(self):
        # Negative: invalid provider -> 400
        st, _, _ = http_req(
            f"{self.base}/api/v2/integrations/email-sources",
            method="POST",
            headers={**self.tok_admin, "Content-Type": "application/json"},
            data=json.dumps({"name": "Bad", "provider": "pop3"}).encode(),
        )
        self.assertEqual(st, 400)

        # Positive: create Gmail API source -> 201
        st, _, body = http_req(
            f"{self.base}/api/v2/integrations/email-sources",
            method="POST",
            headers={**self.tok_admin, "Content-Type": "application/json"},
            data=json.dumps({"name": "Support Inbox", "provider": "gmail_api", "defaultBusinessUnitId": "bu-acme"}).encode(),
        )
        self.assertEqual(st, 201, f"Create email source failed: {st} {body}")
        src = json.loads(body)
        sid = src["id"]
        self.assertEqual(src["provider"], "gmail_api")
        self.assertEqual(src["defaultBusinessUnitId"], "bu-acme")
        self.assertIsNone(src["lastPolledAt"])

        # Positive: trigger poll -> 202 and sets lastPolledAt
        st, _, body = http_req(f"{self.base}/api/v2/integrations/email-sources/{sid}/poll", method="POST", headers=self.tok_admin)
        self.assertEqual(st, 202)
        self.assertEqual(json.loads(body), {"accepted": True, "sourceId": sid})

        listed = json.loads(http_req(f"{self.base}/api/v2/integrations/email-sources", headers=self.tok_admin)[2])["items"]
        self.assertEqual(len(listed), 1)
        self.assertIsNotNone(listed[0]["lastPolledAt"])

        # Negative: poll unknown source -> 404
        self.assertEqual(http_req(f"{self.base}/api/v2/integrations/email-sources/no-such-id/poll", method="POST", headers=self.tok_admin)[0], 404)

    def test_03_webhooks_positive_and_negative(self):
        # Negative: invalid URL or event -> 400
        for bad in (
            {"name": "BadURL", "url": "ftp://example.com", "event": "ticket_created"},
            {"name": "BadEvt", "url": "https://hooks.example.com/a", "event": "unknown_event"},
        ):
            st, _, _ = http_req(
                f"{self.base}/api/v2/integrations/webhooks",
                method="POST",
                headers={**self.tok_admin, "Content-Type": "application/json"},
                data=json.dumps(bad).encode(),
            )
            self.assertEqual(st, 400)

        # Positive: create webhook -> 201, list -> 1 item, delete -> 204, repeat -> 404
        st, _, body = http_req(
            f"{self.base}/api/v2/integrations/webhooks",
            method="POST",
            headers={**self.tok_admin, "Content-Type": "application/json"},
            data=json.dumps({"name": "Slack Triage", "url": "https://hooks.example.com/triage", "event": "ticket_created", "secret": "s3cr3t"}).encode(),
        )
        self.assertEqual(st, 201, f"Create webhook failed: {st} {body}")
        wid = json.loads(body)["id"]
        self.assertEqual(len(json.loads(http_req(f"{self.base}/api/v2/integrations/webhooks", headers=self.tok_admin)[2])["items"]), 1)

        self.assertEqual(http_req(f"{self.base}/api/v2/integrations/webhooks/{wid}", method="DELETE", headers=self.tok_admin)[0], 204)
        self.assertEqual(http_req(f"{self.base}/api/v2/integrations/webhooks/{wid}", method="DELETE", headers=self.tok_admin)[0], 404)

    def test_04_notifications_positive_and_cross_user_isolation(self):
        # Positive: Alice sees only her 2 notifications (1 unread)
        st, _, body = http_req(f"{self.base}/api/v2/integrations/notifications", headers=self.tok_alice)
        self.assertEqual(st, 200)
        res = json.loads(body)
        self.assertEqual(len(res["items"]), 2)
        self.assertEqual(res["unreadCount"], 1)

        # Negative: Alice CANNOT mark Bob's notification read -> 404 (no existence leak!)
        self.assertEqual(http_req(f"{self.base}/api/v2/integrations/notifications/n-bob-1/read", method="POST", headers=self.tok_alice)[0], 404)

        # Positive: Alice marks her own unread notification read -> 204, unreadCount drops to 0
        self.assertEqual(http_req(f"{self.base}/api/v2/integrations/notifications/n-alice-1/read", method="POST", headers=self.tok_alice)[0], 204)
        res2 = json.loads(http_req(f"{self.base}/api/v2/integrations/notifications", headers=self.tok_alice)[2])
        self.assertEqual(res2["unreadCount"], 0)

    def test_05_message_routes_and_transactional_outbox_lease_ack_nack(self):
        # Negative: unapproved provider rejected (400)
        st, _, _ = http_req(
            f"{self.base}/api/v2/integrations/clients/c-acme/message-routes",
            method="POST",
            headers={**self.tok_alice, "Content-Type": "application/json"},
            data=json.dumps({"channel": "email", "provider": "rogue_mailer", "providerConfig": {}}).encode(),
        )
        self.assertEqual(st, 400)

        # Negative: Alice cannot configure Beta's route (403)
        st, _, _ = http_req(
            f"{self.base}/api/v2/integrations/clients/c-beta/message-routes",
            method="POST",
            headers={**self.tok_alice, "Content-Type": "application/json"},
            data=json.dumps({"channel": "email", "provider": "mailgun", "providerConfig": {}}).encode(),
        )
        self.assertEqual(st, 403)

        # Positive: Alice configures Acme's email -> mailgun route (201)
        st, _, body = http_req(
            f"{self.base}/api/v2/integrations/clients/c-acme/message-routes",
            method="POST",
            headers={**self.tok_alice, "Content-Type": "application/json"},
            data=json.dumps({"channel": "email", "provider": "mailgun", "providerConfig": {"domain": "mg.acme.com", "secretRef": "sm://acme/mg"}}).encode(),
        )
        self.assertEqual(st, 201, f"Create client route failed: {st} {body}")

        # Worker without token -> 401
        self.assertEqual(
            http_req(
                f"{self.base}/api/v2/integrations/outbox/lease",
                method="POST",
                headers={"Content-Type": "application/json"},
                data=json.dumps({"workerId": "w1", "channel": "email", "provider": "mailgun"}).encode(),
            )[0],
            401,
        )

        # Worker leases due email/mailgun message via SKIP LOCKED
        w_hdr = {"Authorization": f"Bearer {WORKER_TOKEN}", "Content-Type": "application/json"}
        st, _, body = http_req(
            f"{self.base}/api/v2/integrations/outbox/lease",
            method="POST",
            headers=w_hdr,
            data=json.dumps({"workerId": "mailgun-worker-1", "channel": "email", "provider": "mailgun", "batchSize": 5}).encode(),
        )
        self.assertEqual(st, 200, f"Lease failed: {st} {body}")
        leased = json.loads(body)["items"]
        self.assertEqual(len(leased), 1)
        self.assertEqual(leased[0]["message"]["id"], "msg-acme-1")
        self.assertEqual(leased[0]["route"]["provider"], "mailgun")

        # Second concurrent lease returns empty (SKIP LOCKED!)
        leased2 = json.loads(
            http_req(
                f"{self.base}/api/v2/integrations/outbox/lease",
                method="POST",
                headers=w_hdr,
                data=json.dumps({"workerId": "mailgun-worker-2", "channel": "email", "provider": "mailgun"}).encode(),
            )[2]
        )["items"]
        self.assertEqual(len(leased2), 0)

        # Worker nacks with deadLetter=true -> admin retries -> worker leases & acks
        self.assertEqual(
            http_req(
                f"{self.base}/api/v2/integrations/outbox/msg-acme-1/nack",
                method="POST",
                headers=w_hdr,
                data=json.dumps({"error": "550 mailbox unavailable", "deadLetter": True}).encode(),
            )[0],
            204,
        )
        st, _, body = http_req(f"{self.base}/api/v2/integrations/outbox/msg-acme-1/retry", method="POST", headers=self.tok_admin)
        self.assertEqual(st, 200)
        self.assertEqual(json.loads(body)["status"], "pending")

        leased3 = json.loads(
            http_req(
                f"{self.base}/api/v2/integrations/outbox/lease",
                method="POST",
                headers=w_hdr,
                data=json.dumps({"workerId": "mailgun-worker-1", "channel": "email", "provider": "mailgun"}).encode(),
            )[2]
        )["items"]
        self.assertEqual(len(leased3), 1)
        self.assertEqual(
            http_req(
                f"{self.base}/api/v2/integrations/outbox/msg-acme-1/ack",
                method="POST",
                headers=w_hdr,
                data=json.dumps({"providerMessageId": "mg-98765"}).encode(),
            )[0],
            204,
        )
        outbox_items = json.loads(http_req(f"{self.base}/api/v2/integrations/outbox", headers=self.tok_admin)[2])["items"]
        self.assertEqual(outbox_items[0]["status"], "delivered")


if __name__ == "__main__":
    unittest.main(verbosity=2)

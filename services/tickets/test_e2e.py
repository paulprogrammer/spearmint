#!/usr/bin/env python3
"""End-to-end integration test suite for Spearmint Tickets (/api/v2/tickets).

Spins up Postgres + an in-process IAP JWKS mock + localhost/spearmint-tickets:0.1.2,
and tests all 19 routes in packages/contracts/v2/domains/tickets.yaml including:
  - Staff CRUD, metrics, by-message threading, BU transfer, public/internal comments, time entries
  - Strictly segregated PortalTicket DTO (internal comments never leaked)
  - Cross-tenant 404 (no existence leak) vs same-tenant different-BU 403
  - Admin-only DELETE enforcement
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
import urllib.parse
import urllib.request

IMAGE = os.environ.get("TICKETS_IMAGE", "localhost/spearmint-tickets:0.1.10")
PG_IMAGE = os.environ.get("PG_IMAGE", "docker.io/library/postgres:17-alpine")
IAP_AUD = "/projects/12345/global/backendServices/spearmint"
IAP_KID = "tickets-iap-ec-1"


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
    out = subprocess.check_output(
        ["openssl", "ec", "-in", pem_path, "-text", "-noout"],
        text=True,
        stderr=subprocess.DEVNULL,
    )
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
    assert len(pub_bytes) == 65 and pub_bytes[0] == 0x04
    x, y = pub_bytes[1:33], pub_bytes[33:65]
    return pem_path, {
        "keys": [
            {
                "kty": "EC",
                "crv": "P-256",
                "alg": "ES256",
                "use": "sig",
                "kid": IAP_KID,
                "x": b64u(x),
                "y": b64u(y),
            }
        ]
    }


def der_sig_to_raw_p256(der: bytes) -> bytes:
    assert der[0] == 0x30
    idx = 2
    assert der[idx] == 0x02
    r_len = der[idx + 1]
    r = der[idx + 2 : idx + 2 + r_len]
    idx = idx + 2 + r_len
    assert der[idx] == 0x02
    s_len = der[idx + 1]
    s = der[idx + 2 : idx + 2 + s_len]
    return r[-32:].rjust(32, b"\x00") + s[-32:].rjust(32, b"\x00")


def sign_iap(pem_path: str, email: str) -> dict:
    now = int(time.time())
    hdr = b64u(json.dumps({"alg": "ES256", "typ": "JWT", "kid": IAP_KID}, separators=(",", ":")).encode())
    payload = b64u(
        json.dumps(
            {
                "iss": "https://cloud.google.com/iap",
                "aud": IAP_AUD,
                "sub": f"iap:{email}",
                "email": email,
                "iat": now - 5,
                "exp": now + 300,
            },
            separators=(",", ":"),
        ).encode()
    )
    proc = subprocess.run(
        ["openssl", "dgst", "-sha256", "-sign", pem_path],
        input=f"{hdr}.{payload}".encode("ascii"),
        stdout=subprocess.PIPE,
        stderr=subprocess.PIPE,
        check=True,
    )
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
CREATE TABLE "Client" (
  "id" TEXT PRIMARY KEY,
  "name" TEXT NOT NULL,
  "active" BOOLEAN NOT NULL DEFAULT true,
  "createdAt" TIMESTAMP(3) NOT NULL DEFAULT CURRENT_TIMESTAMP,
  "updatedAt" TIMESTAMP(3) NOT NULL DEFAULT CURRENT_TIMESTAMP
);
CREATE TABLE "BusinessUnit" (
  "id" TEXT PRIMARY KEY,
  "clientId" TEXT NOT NULL REFERENCES "Client"("id") ON DELETE CASCADE,
  "name" TEXT NOT NULL,
  "slug" TEXT NOT NULL UNIQUE,
  "active" BOOLEAN NOT NULL DEFAULT true,
  "createdAt" TIMESTAMP(3) NOT NULL DEFAULT CURRENT_TIMESTAMP,
  "updatedAt" TIMESTAMP(3) NOT NULL DEFAULT CURRENT_TIMESTAMP
);
CREATE TABLE "User" (
  "id" TEXT PRIMARY KEY,
  "createdAt" TIMESTAMP(3) NOT NULL DEFAULT CURRENT_TIMESTAMP,
  "updatedAt" TIMESTAMP(3) NOT NULL DEFAULT CURRENT_TIMESTAMP,
  "name" TEXT NOT NULL,
  "email" TEXT NOT NULL UNIQUE,
  "isAdmin" BOOLEAN NOT NULL DEFAULT false,
  "external_user" BOOLEAN NOT NULL DEFAULT false
);
CREATE TABLE "UserBusinessUnit" (
  "userId" TEXT NOT NULL REFERENCES "User"("id") ON DELETE CASCADE,
  "businessUnitId" TEXT NOT NULL REFERENCES "BusinessUnit"("id") ON DELETE CASCADE,
  "source" TEXT NOT NULL DEFAULT 'manual',
  "createdAt" TIMESTAMP(3) NOT NULL DEFAULT CURRENT_TIMESTAMP,
  PRIMARY KEY ("userId", "businessUnitId")
);
CREATE TYPE "DomainStatus" AS ENUM ('pending_verification', 'active', 'disabled');
CREATE TABLE "CustomDomain" (
  "id" TEXT PRIMARY KEY,
  "clientId" TEXT NOT NULL REFERENCES "Client"("id") ON DELETE CASCADE,
  "hostname" TEXT NOT NULL UNIQUE,
  "surface" TEXT NOT NULL DEFAULT 'both',
  "status" "DomainStatus" NOT NULL DEFAULT 'pending_verification'
);
CREATE TABLE "Ticket" (
  "id" TEXT PRIMARY KEY,
  "createdAt" TIMESTAMP(3) NOT NULL DEFAULT CURRENT_TIMESTAMP,
  "updatedAt" TIMESTAMP(3) NOT NULL DEFAULT CURRENT_TIMESTAMP,
  "name" TEXT,
  "title" TEXT NOT NULL,
  "detail" TEXT,
  "email" TEXT,
  "isComplete" BOOLEAN NOT NULL DEFAULT false,
  "hidden" BOOLEAN NOT NULL DEFAULT false,
  "public" BOOLEAN NOT NULL DEFAULT false,
  "priority" TEXT NOT NULL DEFAULT 'normal',
  "linked" JSONB,
  "fromImap" BOOLEAN NOT NULL DEFAULT false,
  "Number" SERIAL NOT NULL,
  "userId" TEXT REFERENCES "User"("id") ON DELETE SET NULL,
  "clientId" TEXT REFERENCES "Client"("id") ON DELETE SET NULL,
  "businessUnitId" TEXT REFERENCES "BusinessUnit"("id") ON DELETE SET NULL
);
CREATE TABLE "Comment" (
  "id" TEXT PRIMARY KEY,
  "createdAt" TIMESTAMP(3) NOT NULL DEFAULT CURRENT_TIMESTAMP,
  "text" TEXT NOT NULL,
  "public" BOOLEAN NOT NULL DEFAULT false,
  "reply" BOOLEAN NOT NULL DEFAULT false,
  "userId" TEXT REFERENCES "User"("id") ON DELETE SET NULL,
  "ticketId" TEXT NOT NULL REFERENCES "Ticket"("id") ON DELETE CASCADE
);
CREATE TABLE "TimeTracking" (
  "id" TEXT PRIMARY KEY,
  "createdAt" TIMESTAMP(3) NOT NULL DEFAULT CURRENT_TIMESTAMP,
  "updatedAt" TIMESTAMP(3) NOT NULL DEFAULT CURRENT_TIMESTAMP,
  "title" TEXT NOT NULL,
  "time" INTEGER NOT NULL,
  "userId" TEXT REFERENCES "User"("id") ON DELETE SET NULL,
  "clientId" TEXT REFERENCES "Client"("id") ON DELETE SET NULL,
  "ticketId" TEXT REFERENCES "Ticket"("id") ON DELETE CASCADE
);

INSERT INTO "Client" ("id", "name") VALUES ('c-acme', 'Acme Corp'), ('c-beta', 'Beta LLC');
INSERT INTO "CustomDomain" ("id", "clientId", "hostname", "status") VALUES
  ('d-acme', 'c-acme', 'support.acme.com', 'active'),
  ('d-beta', 'c-beta', 'help.beta.io', 'active'),
  ('d-pending', 'c-acme', 'pending.acme.com', 'pending_verification');
INSERT INTO "BusinessUnit" ("id", "clientId", "name", "slug") VALUES
  ('bu-acme-eng', 'c-acme', 'Acme Engineering', 'acme-eng'),
  ('bu-acme-ops', 'c-acme', 'Acme Operations', 'acme-ops'),
  ('bu-beta', 'c-beta', 'Beta Core', 'beta-core');
INSERT INTO "User" ("id", "name", "email", "isAdmin", "external_user") VALUES
  ('u-admin', 'Admin', 'admin@barefootcoders.com', true, false),
  ('u-staff', 'Staff', 'staff@barefootcoders.com', false, false),
  ('u-alice', 'Alice', 'alice@acme.com', false, true),
  ('u-carol', 'Carol', 'carol@acme.com', false, true),
  ('u-bob', 'Bob', 'bob@beta.com', false, true);
INSERT INTO "UserBusinessUnit" ("userId", "businessUnitId", "source") VALUES
  ('u-alice', 'bu-acme-eng', 'manual'),
  ('u-carol', 'bu-acme-ops', 'manual'),
  ('u-bob', 'bu-beta', 'manual');
"""


class TicketsServiceE2ETests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.tmpdir = tempfile.mkdtemp(prefix="spearmint-tickets-e2e-")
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
            if subprocess.run(
                ["podman", "exec", cls.pg_cid, "pg_isready", "-h", "127.0.0.1", "-p", str(cls.pg_port), "-U", "postgres"],
                stdout=subprocess.DEVNULL,
                stderr=subprocess.DEVNULL,
            ).returncode == 0:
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
                "-e", f"TICKETS_PORT={cls.svc_port}",
                "-e", f"DATABASE_URL=postgresql://postgres:testpass@127.0.0.1:{cls.pg_port}/spearmint",
                "-e", f"IAP_AUDIENCE={IAP_AUD}",
                "-e", f"JOSE_IAP_JWKS_URL=http://127.0.0.1:{cls.jwks_port}/jwks.json",
                "-e", "JOSE_ALLOW_INSECURE_HTTP=1",
                "-e", "LLM_FETCH_ALLOW_PRIVATE_NET=1",
                IMAGE,
            ],
            text=True,
        ).strip()
        wait_tcp("127.0.0.1", cls.svc_port)
        cls.base = f"http://127.0.0.1:{cls.svc_port}"
        cls.tok_admin = sign_iap(cls.pem_path, "admin@barefootcoders.com")
        cls.tok_staff = sign_iap(cls.pem_path, "staff@barefootcoders.com")
        cls.tok_alice = sign_iap(cls.pem_path, "alice@acme.com")
        cls.tok_carol = sign_iap(cls.pem_path, "carol@acme.com")
        cls.tok_bob = sign_iap(cls.pem_path, "bob@beta.com")

    @classmethod
    def tearDownClass(cls):
        subprocess.run(["podman", "stop", "-t", "2", cls.svc_cid], check=False, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
        subprocess.run(["podman", "stop", "-t", "2", cls.pg_cid], check=False, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
        cls.jwks_srv.shutdown()
        cls.jwks_srv.server_close()
        shutil.rmtree(cls.tmpdir, ignore_errors=True)

    def test_01_health_probes_and_auth_gates(self):
        for path in ("/livez", "/readyz", "/healthz", "/healthz/shallow", "/healthz/deep"):
            st, _, body = http_req(self.base + path)
            self.assertEqual(st, 200, f"{path} -> {st} {body}")
            self.assertTrue(json.loads(body)["healthy"])

        self.assertEqual(http_req(f"{self.base}/api/v2/tickets")[0], 401)
        self.assertEqual(http_req(f"{self.base}/api/v2/tickets", headers=self.tok_alice)[0], 403)
        self.assertEqual(http_req(f"{self.base}/api/v2/tickets/metrics", headers=self.tok_alice)[0], 403)

    def test_02_staff_ticket_lifecycle_comments_time_and_transfer(self):
        # Create staff ticket with externalMessageId and BU
        st, _, body = http_req(
            f"{self.base}/api/v2/tickets",
            method="POST",
            headers={**self.tok_staff, "Content-Type": "application/json"},
            data=json.dumps({
                "title": "VPN tunnel flapping",
                "detail": "Drops every 5m",
                "priority": "high",
                "businessUnitId": "bu-acme-eng",
                "externalMessageId": "msg-vpn-001@acme.com",
            }).encode(),
        )
        self.assertEqual(st, 201, f"Create ticket failed: {st} {body}")
        t = json.loads(body)
        tid = t["id"]
        self.assertEqual(t["priority"], "high")
        self.assertEqual(t["businessUnit"]["slug"], "acme-eng")
        self.assertEqual(t["externalMessageId"], "msg-vpn-001@acme.com")

        # Lookup by RFC 5322 Message-ID
        st, _, body = http_req(f"{self.base}/api/v2/tickets/by-message/msg-vpn-001@acme.com", headers=self.tok_staff)
        self.assertEqual(st, 200)
        self.assertEqual(json.loads(body)["id"], tid)

        # Metrics (1 open, 0 closed, 1 unassigned)
        st, _, body = http_req(f"{self.base}/api/v2/tickets/metrics", headers=self.tok_staff)
        self.assertEqual(st, 200)
        m = json.loads(body)
        self.assertEqual((m["open"], m["closed"], m["unassigned"]), (1, 0, 1))

        # Add one public comment and one internal staff comment
        st, _, body = http_req(
            f"{self.base}/api/v2/tickets/{tid}/comments",
            method="POST",
            headers={**self.tok_staff, "Content-Type": "application/json"},
            data=json.dumps({"text": "We are investigating.", "public": True}).encode(),
        )
        self.assertEqual(st, 201)
        self.assertTrue(json.loads(body)["public"])

        st, _, body = http_req(
            f"{self.base}/api/v2/tickets/{tid}/comments",
            method="POST",
            headers={**self.tok_staff, "Content-Type": "application/json"},
            data=json.dumps({"text": "INTERNAL: customer firewall firmware is ancient.", "public": False}).encode(),
        )
        self.assertEqual(st, 201)
        self.assertFalse(json.loads(body)["public"])

        # Staff view sees BOTH comments
        st, _, body = http_req(f"{self.base}/api/v2/tickets/{tid}", headers=self.tok_staff)
        self.assertEqual(st, 200)
        self.assertEqual(len(json.loads(body)["comments"]), 2)

        # Portal view for Alice (same BU) sees ONLY the public comment (never internal!)
        st, _, body = http_req(f"{self.base}/api/v2/tickets/portal/{tid}", headers=self.tok_alice)
        self.assertEqual(st, 200)
        pt = json.loads(body)
        self.assertEqual(len(pt["comments"]), 1)
        self.assertEqual(pt["comments"][0]["text"], "We are investigating.")
        self.assertNotIn("requesterEmail", pt)
        self.assertNotIn("assignedToId", pt)

        # Log time entry (invalid 0 -> 400, valid 45 -> 201)
        st, _, _ = http_req(
            f"{self.base}/api/v2/tickets/{tid}/time-entries",
            method="POST",
            headers={**self.tok_staff, "Content-Type": "application/json"},
            data=json.dumps({"minutes": 0}).encode(),
        )
        self.assertEqual(st, 400)
        st, _, body = http_req(
            f"{self.base}/api/v2/tickets/{tid}/time-entries",
            method="POST",
            headers={**self.tok_staff, "Content-Type": "application/json"},
            data=json.dumps({"minutes": 45, "title": "Packet capture"}).encode(),
        )
        self.assertEqual(st, 201)
        self.assertEqual(json.loads(body)["minutes"], 45)

        # Update ticket (assign + close) & verify metrics update
        st, _, body = http_req(
            f"{self.base}/api/v2/tickets/{tid}",
            method="PATCH",
            headers={**self.tok_staff, "Content-Type": "application/json"},
            data=json.dumps({"assignedToId": "u-staff", "isComplete": True}).encode(),
        )
        self.assertEqual(st, 200)
        self.assertTrue(json.loads(body)["isComplete"])
        self.assertEqual(json.loads(body)["assignedToId"], "u-staff")

        # Transfer BU to bu-acme-ops -> now Carol (Acme Ops) gets 200, Alice (Acme Eng) gets 403, Bob (Beta) gets 404!
        st, _, body = http_req(
            f"{self.base}/api/v2/tickets/{tid}/business-unit",
            method="PUT",
            headers={**self.tok_staff, "Content-Type": "application/json"},
            data=json.dumps({"businessUnitId": "bu-acme-ops"}).encode(),
        )
        self.assertEqual(st, 200)
        self.assertEqual(json.loads(body)["businessUnit"]["slug"], "acme-ops")

        self.assertEqual(http_req(f"{self.base}/api/v2/tickets/portal/{tid}", headers=self.tok_carol)[0], 200)
        self.assertEqual(http_req(f"{self.base}/api/v2/tickets/portal/{tid}", headers=self.tok_alice)[0], 403)
        self.assertEqual(http_req(f"{self.base}/api/v2/tickets/portal/{tid}", headers=self.tok_bob)[0], 404)

        # Non-admin staff cannot delete (403); admin deletes (204)
        self.assertEqual(http_req(f"{self.base}/api/v2/tickets/{tid}", method="DELETE", headers=self.tok_staff)[0], 403)
        self.assertEqual(http_req(f"{self.base}/api/v2/tickets/{tid}", method="DELETE", headers=self.tok_admin)[0], 204)
        self.assertEqual(http_req(f"{self.base}/api/v2/tickets/{tid}", method="DELETE", headers=self.tok_admin)[0], 404)

    def test_03_portal_creation_comments_and_tenant_isolation(self):
        # Cross-tenant BU -> 404; same-tenant different BU -> 403
        st, _, _ = http_req(
            f"{self.base}/api/v2/tickets/portal",
            method="POST",
            headers={**self.tok_alice, "Content-Type": "application/json"},
            data=json.dumps({"title": "Cross tenant attempt", "businessUnitId": "bu-beta"}).encode(),
        )
        self.assertEqual(st, 404)

        st, _, _ = http_req(
            f"{self.base}/api/v2/tickets/portal",
            method="POST",
            headers={**self.tok_alice, "Content-Type": "application/json"},
            data=json.dumps({"title": "Wrong BU attempt", "businessUnitId": "bu-acme-ops"}).encode(),
        )
        self.assertEqual(st, 403)

        # Alice creates portal ticket (auto-resolves single active BU bu-acme-eng)
        st, _, body = http_req(
            f"{self.base}/api/v2/tickets/portal",
            method="POST",
            headers={**self.tok_alice, "Content-Type": "application/json"},
            data=json.dumps({"title": "Cannot print invoices", "detail": "Tray 2 jam"}).encode(),
        )
        self.assertEqual(st, 201, f"Portal create failed: {st} {body}")
        pt = json.loads(body)
        tid = pt["id"]
        self.assertEqual(pt["businessUnit"]["slug"], "acme-eng")

        # Portal comment: Bob -> 404, Carol -> 403, Alice -> 201
        cdata = json.dumps({"text": "Still jammed after reboot."}).encode()
        self.assertEqual(http_req(f"{self.base}/api/v2/tickets/portal/{tid}/comments", method="POST", headers={**self.tok_bob, "Content-Type": "application/json"}, data=cdata)[0], 404)
        self.assertEqual(http_req(f"{self.base}/api/v2/tickets/portal/{tid}/comments", method="POST", headers={**self.tok_carol, "Content-Type": "application/json"}, data=cdata)[0], 403)
        st, _, body = http_req(f"{self.base}/api/v2/tickets/portal/{tid}/comments", method="POST", headers={**self.tok_alice, "Content-Type": "application/json"}, data=cdata)
        self.assertEqual(st, 201)
        self.assertEqual(json.loads(body)["authorName"], "Alice")

        # Portal list scoping: Alice sees 1, Carol sees 0, Bob sees 0
        self.assertEqual(len(json.loads(http_req(f"{self.base}/api/v2/tickets/portal", headers=self.tok_alice)[2])["items"]), 1)
        self.assertEqual(len(json.loads(http_req(f"{self.base}/api/v2/tickets/portal", headers=self.tok_carol)[2])["items"]), 0)
        self.assertEqual(len(json.loads(http_req(f"{self.base}/api/v2/tickets/portal", headers=self.tok_bob)[2])["items"]), 0)

    def test_04_public_ticket_browsing_cname_isolation_and_pii_redaction(self):
        acme_hdr = {"X-Forwarded-Host": "support.acme.com"}
        beta_hdr = {"X-Forwarded-Host": "help.beta.io"}

        # Fail-closed: unmapped or pending host -> 404; anonymous POST -> 405 Method Not Allowed (account required to create)
        self.assertEqual(http_req(f"{self.base}/api/v2/tickets/public")[0], 404)
        self.assertEqual(http_req(f"{self.base}/api/v2/tickets/public", headers={"X-Forwarded-Host": "pending.acme.com"})[0], 404)
        self.assertEqual(http_req(f"{self.base}/api/v2/tickets/public", method="POST", headers={**acme_hdr, "Content-Type": "application/json"}, data=b'{"title":"anon"}')[0], 405)

        # Staff creates a PRIVATE ticket (default public=false) for Acme with requesterEmail PII
        st, _, body = http_req(
            f"{self.base}/api/v2/tickets",
            method="POST",
            headers={**self.tok_staff, "Content-Type": "application/json"},
            data=json.dumps({
                "title": "Public Outage Tracker",
                "detail": "Investigating API latency",
                "priority": "high",
                "businessUnitId": "bu-acme-eng",
                "requesterName": "VIP User",
                "requesterEmail": "vip@acme.com",
            }).encode(),
        )
        self.assertEqual(st, 201)
        t = json.loads(body)
        tid = t["id"]
        self.assertFalse(t["public"])

        # Add one public comment and one internal comment
        http_req(f"{self.base}/api/v2/tickets/{tid}/comments", method="POST", headers={**self.tok_staff, "Content-Type": "application/json"}, data=json.dumps({"text": "Public status update", "public": True}).encode())
        http_req(f"{self.base}/api/v2/tickets/{tid}/comments", method="POST", headers={**self.tok_staff, "Content-Type": "application/json"}, data=json.dumps({"text": "INTERNAL SECRET NOTE", "public": False}).encode())

        # While private: NOT visible on Acme's public browser
        self.assertEqual(http_req(f"{self.base}/api/v2/tickets/public/{tid}", headers=acme_hdr)[0], 404)
        self.assertEqual(json.loads(http_req(f"{self.base}/api/v2/tickets/public", headers=acme_hdr)[2])["items"], [])

        # Staff marks ticket public=true
        st, _, body = http_req(
            f"{self.base}/api/v2/tickets/{tid}",
            method="PATCH",
            headers={**self.tok_staff, "Content-Type": "application/json"},
            data=json.dumps({"public": True}).encode(),
        )
        self.assertEqual(st, 200)
        self.assertTrue(json.loads(body)["public"])

        # Anonymous browse on Acme CNAME: visible, PII stripped, only public comment included
        st, _, body = http_req(f"{self.base}/api/v2/tickets/public", headers=acme_hdr)
        self.assertEqual(st, 200)
        items = json.loads(body)["items"]
        self.assertEqual(len(items), 1)
        self.assertEqual(items[0]["id"], tid)
        self.assertNotIn("requesterEmail", items[0])
        self.assertNotIn("vip@acme.com", body.decode())

        st, _, body = http_req(f"{self.base}/api/v2/tickets/public/{tid}", headers=acme_hdr)
        self.assertEqual(st, 200)
        pub_t = json.loads(body)
        self.assertNotIn("requesterEmail", pub_t)
        self.assertNotIn("INTERNAL SECRET NOTE", body.decode())
        self.assertEqual([c["text"] for c in pub_t["comments"]], ["Public status update"])

        # Cross-tenant isolation: Beta CNAME sees 0 items and 404 on Acme's public ticket ID
        self.assertEqual(json.loads(http_req(f"{self.base}/api/v2/tickets/public", headers=beta_hdr)[2])["items"], [])
        self.assertEqual(http_req(f"{self.base}/api/v2/tickets/public/{tid}", headers=beta_hdr)[0], 404)


if __name__ == "__main__":
    unittest.main(verbosity=2)

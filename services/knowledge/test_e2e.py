#!/usr/bin/env python3
"""Positive & negative integration test suite for Spearmint Knowledge (/api/v2/knowledge).

Spins up Postgres + IAP JWKS mock + localhost/spearmint-knowledge:0.1.1 and tests
all 13 routes in packages/contracts/v2/domains/knowledge.yaml:
  - Positive: public KB reads, staff draft authoring, publish/unpublish, admin delete,
    per-user staff notebook creation and listing.
  - Negative: unauthenticated 401 on staff routes, external-user 403, non-admin DELETE 403,
    draft articles hidden (404) from public KB, missing required fields 400, duplicate slug 409,
    unknown ID/slug 404, and cross-staff notebook isolation.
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

IMAGE = os.environ.get("KNOWLEDGE_IMAGE", "localhost/spearmint-knowledge:0.1.6")
PG_IMAGE = os.environ.get("PG_IMAGE", "docker.io/library/postgres:17-alpine")
IAP_AUD = "/projects/12345/global/backendServices/spearmint"
IAP_KID = "kb-iap-ec-1"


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
CREATE TABLE "Client" (
  "id" TEXT PRIMARY KEY,
  "name" TEXT NOT NULL,
  "active" BOOLEAN NOT NULL DEFAULT true
);
CREATE TYPE "DomainStatus" AS ENUM ('pending_verification', 'active', 'disabled');
CREATE TABLE "CustomDomain" (
  "id" TEXT PRIMARY KEY,
  "clientId" TEXT NOT NULL REFERENCES "Client"("id") ON DELETE CASCADE,
  "hostname" TEXT NOT NULL UNIQUE,
  "surface" TEXT NOT NULL DEFAULT 'both',
  "status" "DomainStatus" NOT NULL DEFAULT 'pending_verification'
);
CREATE TABLE "knowledgeBase" (
  "id" TEXT PRIMARY KEY,
  "createdAt" TIMESTAMP(3) NOT NULL DEFAULT CURRENT_TIMESTAMP,
  "updatedAt" TIMESTAMP(3) NOT NULL DEFAULT CURRENT_TIMESTAMP,
  "clientId" TEXT NOT NULL REFERENCES "Client"("id") ON DELETE CASCADE,
  "title" TEXT NOT NULL,
  "slug" TEXT NOT NULL,
  "content" TEXT NOT NULL,
  "tags" TEXT[] NOT NULL DEFAULT ARRAY[]::TEXT[],
  "author" TEXT NOT NULL,
  "public" BOOLEAN NOT NULL DEFAULT false,
  "ticketId" TEXT,
  UNIQUE ("clientId", "slug")
);
CREATE TABLE "Notes" (
  "id" TEXT PRIMARY KEY,
  "createdAt" TIMESTAMP(3) NOT NULL DEFAULT CURRENT_TIMESTAMP,
  "updatedAt" TIMESTAMP(3) NOT NULL DEFAULT CURRENT_TIMESTAMP,
  "title" TEXT NOT NULL,
  "note" TEXT NOT NULL,
  "Favourited" BOOLEAN NOT NULL DEFAULT false,
  "userId" TEXT NOT NULL REFERENCES "User"("id") ON DELETE CASCADE
);

INSERT INTO "Client" ("id", "name", "active") VALUES
  ('c-acme', 'Acme Corp', true),
  ('c-beta', 'Beta Health', true),
  ('c-inactive', 'Inactive Co', false);

INSERT INTO "CustomDomain" ("id", "clientId", "hostname", "status") VALUES
  ('d-acme', 'c-acme', 'support.acme.com', 'active'),
  ('d-beta', 'c-beta', 'help.beta.io', 'active'),
  ('d-pending', 'c-acme', 'pending.acme.com', 'pending_verification'),
  ('d-inactive', 'c-inactive', 'help.inactive.com', 'active');

INSERT INTO "User" ("id", "name", "email", "isAdmin", "external_user") VALUES
  ('u-admin', 'Admin', 'admin@barefootcoders.com', true, false),
  ('u-staff-a', 'Staff A', 'staff-a@barefootcoders.com', false, false),
  ('u-staff-b', 'Staff B', 'staff-b@barefootcoders.com', false, false),
  ('u-ext', 'External', 'ext@acme.com', false, true);
"""


class KnowledgeServiceE2ETests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.tmpdir = tempfile.mkdtemp(prefix="spearmint-kb-e2e-")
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
                "-e", f"KNOWLEDGE_PORT={cls.svc_port}",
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
        cls.tok_staff_a = sign_iap(cls.pem_path, "staff-a@barefootcoders.com")
        cls.tok_staff_b = sign_iap(cls.pem_path, "staff-b@barefootcoders.com")
        cls.tok_ext = sign_iap(cls.pem_path, "ext@acme.com")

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

        # Unauthenticated -> 401 on staff routes; fail-closed 404 on unmapped/pending/inactive hosts; 200 on active CNAME
        self.assertEqual(http_req(f"{self.base}/api/v2/knowledge/public/articles")[0], 404)
        self.assertEqual(http_req(f"{self.base}/api/v2/knowledge/public/articles", headers={"X-Forwarded-Host": "pending.acme.com"})[0], 404)
        self.assertEqual(http_req(f"{self.base}/api/v2/knowledge/public/articles", headers={"X-Forwarded-Host": "help.inactive.com"})[0], 404)
        self.assertEqual(http_req(f"{self.base}/api/v2/knowledge/public/articles", headers={"X-Forwarded-Host": "support.acme.com:443"})[0], 200)
        self.assertEqual(http_req(f"{self.base}/api/v2/knowledge/articles")[0], 401)
        self.assertEqual(http_req(f"{self.base}/api/v2/knowledge/notebooks")[0], 401)

        # External user -> 403 on all staff routes
        self.assertEqual(http_req(f"{self.base}/api/v2/knowledge/articles", headers=self.tok_ext)[0], 403)
        self.assertEqual(http_req(f"{self.base}/api/v2/knowledge/notebooks", headers=self.tok_ext)[0], 403)

    def test_02_articles_positive_negative_and_cname_isolation(self):
        acme_hdr = {"X-Forwarded-Host": "support.acme.com"}
        beta_hdr = {"X-Forwarded-Host": "help.beta.io"}

        # Negative: missing body or missing clientId -> 400
        st, _, _ = http_req(
            f"{self.base}/api/v2/knowledge/articles",
            method="POST",
            headers={**self.tok_staff_a, "Content-Type": "application/json"},
            data=json.dumps({"clientId": "c-acme", "title": "Missing body"}).encode(),
        )
        self.assertEqual(st, 400)
        st, _, _ = http_req(
            f"{self.base}/api/v2/knowledge/articles",
            method="POST",
            headers={**self.tok_staff_a, "Content-Type": "application/json"},
            data=json.dumps({"title": "Missing clientId", "body": "no tenant"}).encode(),
        )
        self.assertEqual(st, 400)

        # Positive: staff creates a DRAFT article for Acme
        st, _, body = http_req(
            f"{self.base}/api/v2/knowledge/articles",
            method="POST",
            headers={**self.tok_staff_a, "Content-Type": "application/json"},
            data=json.dumps({"clientId": "c-acme", "title": "VPN Reset Guide", "body": "Acme Step 1", "tags": ["vpn", "network"], "published": False}).encode(),
        )
        self.assertEqual(st, 201, f"Create draft failed: {st} {body}")
        art = json.loads(body)
        aid = art["id"]
        self.assertEqual(art["clientId"], "c-acme")
        self.assertEqual(art["clientName"], "Acme Corp")
        self.assertEqual(art["slug"], "vpn-reset-guide")
        self.assertFalse(art["published"])
        self.assertEqual(art["tags"], ["vpn", "network"])

        # Negative: draft MUST NOT appear on Acme's public endpoints
        self.assertEqual(http_req(f"{self.base}/api/v2/knowledge/public/articles/vpn-reset-guide", headers=acme_hdr)[0], 404)
        pub_list = json.loads(http_req(f"{self.base}/api/v2/knowledge/public/articles", headers=acme_hdr)[2])
        self.assertEqual(pub_list["items"], [])

        # Positive: Beta can publish an article with the EXACT SAME SLUG (tenant-scoped uniqueness!)
        st, _, body = http_req(
            f"{self.base}/api/v2/knowledge/articles",
            method="POST",
            headers={**self.tok_staff_a, "Content-Type": "application/json"},
            data=json.dumps({"clientId": "c-beta", "title": "Beta VPN Guide", "slug": "vpn-reset-guide", "body": "Beta Step 1", "published": True}).encode(),
        )
        self.assertEqual(st, 201, f"Beta same-slug create failed: {st} {body}")
        beta_art = json.loads(body)
        self.assertEqual(beta_art["clientId"], "c-beta")

        # Positive: Beta's CNAME sees Beta's article; Acme's CNAME still sees 0 (draft hidden, no cross-tenant leak!)
        st, _, body = http_req(f"{self.base}/api/v2/knowledge/public/articles/vpn-reset-guide", headers=beta_hdr)
        self.assertEqual(st, 200)
        self.assertEqual(json.loads(body)["body"], "Beta Step 1")
        self.assertEqual(http_req(f"{self.base}/api/v2/knowledge/public/articles/vpn-reset-guide", headers=acme_hdr)[0], 404)

        # Positive: staff list sees BOTH tenants' articles (cross-tenant service-provider view)
        staff_list = json.loads(http_req(f"{self.base}/api/v2/knowledge/articles", headers=self.tok_staff_a)[2])
        self.assertEqual(len(staff_list["items"]), 2)

        # Negative: duplicate slug within the SAME tenant (Acme) -> 409 Conflict
        st, _, _ = http_req(
            f"{self.base}/api/v2/knowledge/articles",
            method="POST",
            headers={**self.tok_staff_a, "Content-Type": "application/json"},
            data=json.dumps({"clientId": "c-acme", "title": "Duplicate", "slug": "vpn-reset-guide", "body": "dup"}).encode(),
        )
        self.assertEqual(st, 409)

        # Positive: publish Acme's article -> Acme sees Acme's body, Beta still sees Beta's body
        st, _, body = http_req(
            f"{self.base}/api/v2/knowledge/articles/{aid}",
            method="PATCH",
            headers={**self.tok_staff_a, "Content-Type": "application/json"},
            data=json.dumps({"published": True, "body": "Acme Step 1: reboot router"}).encode(),
        )
        self.assertEqual(st, 200)
        self.assertTrue(json.loads(body)["published"])

        st, _, body = http_req(f"{self.base}/api/v2/knowledge/public/articles/vpn-reset-guide", headers=acme_hdr)
        self.assertEqual(st, 200)
        self.assertEqual(json.loads(body)["body"], "Acme Step 1: reboot router")
        acme_items = json.loads(http_req(f"{self.base}/api/v2/knowledge/public/articles", headers=acme_hdr)[2])["items"]
        self.assertEqual([i["clientId"] for i in acme_items], ["c-acme"])
        beta_items = json.loads(http_req(f"{self.base}/api/v2/knowledge/public/articles", headers=beta_hdr)[2])["items"]
        self.assertEqual([i["clientId"] for i in beta_items], ["c-beta"])

        # Negative: update unknown article -> 404; non-admin staff DELETE -> 403
        st, _, _ = http_req(
            f"{self.base}/api/v2/knowledge/articles/does-not-exist",
            method="PATCH",
            headers={**self.tok_staff_a, "Content-Type": "application/json"},
            data=json.dumps({"published": False}).encode(),
        )
        self.assertEqual(st, 404)
        self.assertEqual(http_req(f"{self.base}/api/v2/knowledge/articles/{aid}", method="DELETE", headers=self.tok_staff_a)[0], 403)

        # Positive: admin deletes -> 204, repeat -> 404
        self.assertEqual(http_req(f"{self.base}/api/v2/knowledge/articles/{aid}", method="DELETE", headers=self.tok_admin)[0], 204)
        self.assertEqual(http_req(f"{self.base}/api/v2/knowledge/articles/{aid}", method="DELETE", headers=self.tok_admin)[0], 404)

    def test_03_notebooks_positive_and_cross_user_isolation(self):
        # Negative: missing note -> 400
        st, _, _ = http_req(
            f"{self.base}/api/v2/knowledge/notebooks",
            method="POST",
            headers={**self.tok_staff_a, "Content-Type": "application/json"},
            data=json.dumps({"title": "Empty"}).encode(),
        )
        self.assertEqual(st, 400)

        # Positive: Staff A creates a personal notebook
        st, _, body = http_req(
            f"{self.base}/api/v2/knowledge/notebooks",
            method="POST",
            headers={**self.tok_staff_a, "Content-Type": "application/json"},
            data=json.dumps({"title": "Shift Handoff", "note": "Check DNS TTLs", "favourited": True}).encode(),
        )
        self.assertEqual(st, 201)
        nb = json.loads(body)
        self.assertEqual(nb["title"], "Shift Handoff")
        self.assertTrue(nb["favourited"])

        # Positive: Staff A sees 1 notebook; Negative: Staff B sees 0 (personal isolation!)
        a_items = json.loads(http_req(f"{self.base}/api/v2/knowledge/notebooks", headers=self.tok_staff_a)[2])["items"]
        b_items = json.loads(http_req(f"{self.base}/api/v2/knowledge/notebooks", headers=self.tok_staff_b)[2])["items"]
        self.assertEqual(len(a_items), 1)
        self.assertEqual(len(b_items), 0)


if __name__ == "__main__":
    unittest.main(verbosity=2)

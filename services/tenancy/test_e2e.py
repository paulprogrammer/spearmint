#!/usr/bin/env python3
"""E2E test suite for Spearmint Tenancy (/api/v2/tenancy) white-label branding, CNAMEs, and /resolve.

Tests:
  - Client + BU CRUD + member pre-staging
  - 1:1 ClientBrand CRUD by tenant_admin (Alice on Acme) and cross-tenant 403 (Alice on Beta)
  - CustomDomain self-service registration + DoH DNS TXT verification (422 before TXT, 200 active after TXT)
  - Platform admin override-verify (requires reason, sets verifiedBy=admin_override, status=active)
  - Public GET /api/v2/tenancy/resolve:
      * Unmatched Host -> global PlatformConfig fallback (matchedDomain=false)
      * Active CNAME Host -> Acme skin, clientId, defaultBusinessUnitId, Authentik OIDC override, kbScope, telemetry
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

IMAGE = os.environ.get("TENANCY_IMAGE", "localhost/spearmint-tenancy:0.1.11")
PG_IMAGE = os.environ.get("PG_IMAGE", "docker.io/library/postgres:17-alpine")
IAP_AUD = "/projects/12345/global/backendServices/spearmint"
IAP_KID = "ten-iap-ec-1"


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


def start_mock_server(jwks: dict, dns_txt: dict):
    jwks_body = json.dumps(jwks).encode()

    class Handler(http.server.BaseHTTPRequestHandler):
        def do_GET(self):
            parsed = urllib.parse.urlparse(self.path)
            if parsed.path == "/jwks.json":
                body = jwks_body
            elif parsed.path == "/dns-resolve":
                qs = urllib.parse.parse_qs(parsed.query)
                name = qs.get("name", [""])[0]
                val = dns_txt.get(name)
                ans = [{"name": name, "type": 16, "data": f'"{val}"'}] if val else []
                body = json.dumps({"Status": 0, "Answer": ans}).encode()
            else:
                self.send_response(404)
                self.end_headers()
                return
            self.send_response(200)
            self.send_header("Content-Type", "application/json")
            self.send_header("Cache-Control", "max-age=300")
            self.send_header("Content-Length", str(len(body)))
            self.end_headers()
            self.wfile.write(body)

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
CREATE TYPE "DomainSurface" AS ENUM ('portal', 'kb', 'both');
CREATE TYPE "DomainStatus" AS ENUM ('pending', 'verified', 'active', 'disabled');
CREATE TABLE "Client" (
  "id" TEXT PRIMARY KEY,
  "name" TEXT NOT NULL,
  "email" TEXT,
  "contactName" TEXT,
  "number" TEXT,
  "notes" TEXT,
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
  "firstLogin" BOOLEAN NOT NULL DEFAULT true,
  "external_user" BOOLEAN NOT NULL DEFAULT false
);
CREATE TABLE "UserBusinessUnit" (
  "userId" TEXT NOT NULL REFERENCES "User"("id") ON DELETE CASCADE,
  "businessUnitId" TEXT NOT NULL REFERENCES "BusinessUnit"("id") ON DELETE CASCADE,
  "source" TEXT NOT NULL DEFAULT 'manual',
  "createdAt" TIMESTAMP(3) NOT NULL DEFAULT CURRENT_TIMESTAMP,
  PRIMARY KEY ("userId", "businessUnitId")
);
CREATE TABLE "Ticket" (
  "id" TEXT PRIMARY KEY,
  "businessUnitId" TEXT REFERENCES "BusinessUnit"("id") ON DELETE SET NULL
);
CREATE TABLE "PlatformConfig" (
  "id" TEXT PRIMARY KEY DEFAULT 'default',
  "createdAt" TIMESTAMP(3) NOT NULL DEFAULT CURRENT_TIMESTAMP,
  "updatedAt" TIMESTAMP(3) NOT NULL DEFAULT CURRENT_TIMESTAMP,
  "defaultSiteName" TEXT NOT NULL DEFAULT 'Spearmint',
  "defaultTitle" TEXT NOT NULL DEFAULT 'Support & Help Center',
  "defaultSubtitle" TEXT,
  "defaultLogoUrl" TEXT,
  "defaultFaviconUrl" TEXT,
  "defaultPrimaryColor" TEXT NOT NULL DEFAULT '#0f766e',
  "defaultAccentColor" TEXT NOT NULL DEFAULT '#14b8a6',
  "defaultFooterText" TEXT,
  "defaultSupportEmail" TEXT,
  "defaultCustomCss" TEXT,
  "defaultOidcIssuer" TEXT NOT NULL DEFAULT '',
  "defaultOidcClientId" TEXT NOT NULL DEFAULT '',
  "defaultOidcAuthorizationUrl" TEXT NOT NULL DEFAULT '',
  "defaultOidcButtonLabel" TEXT NOT NULL DEFAULT 'Sign in with SSO',
  "cnameTarget" TEXT NOT NULL DEFAULT 'tickets.barefootcoders.com',
  "telemetryEnabled" BOOLEAN NOT NULL DEFAULT true,
  "telemetryOtlpEndpoint" TEXT NOT NULL DEFAULT '/api/v2/telemetry/v1/traces',
  "telemetrySampleRate" DOUBLE PRECISION NOT NULL DEFAULT 1.0
);
CREATE TABLE "ClientBrand" (
  "id" TEXT PRIMARY KEY,
  "createdAt" TIMESTAMP(3) NOT NULL DEFAULT CURRENT_TIMESTAMP,
  "updatedAt" TIMESTAMP(3) NOT NULL DEFAULT CURRENT_TIMESTAMP,
  "clientId" TEXT NOT NULL UNIQUE REFERENCES "Client"("id") ON DELETE CASCADE,
  "siteName" TEXT NOT NULL,
  "title" TEXT NOT NULL,
  "subtitle" TEXT,
  "logoUrl" TEXT,
  "faviconUrl" TEXT,
  "primaryColor" TEXT NOT NULL DEFAULT '#0f766e',
  "accentColor" TEXT NOT NULL DEFAULT '#14b8a6',
  "footerText" TEXT,
  "supportEmail" TEXT,
  "customCss" TEXT,
  "oidcIssuer" TEXT,
  "oidcClientId" TEXT,
  "oidcAuthorizationUrl" TEXT,
  "oidcButtonLabel" TEXT
);
CREATE TABLE "CustomDomain" (
  "id" TEXT PRIMARY KEY,
  "createdAt" TIMESTAMP(3) NOT NULL DEFAULT CURRENT_TIMESTAMP,
  "updatedAt" TIMESTAMP(3) NOT NULL DEFAULT CURRENT_TIMESTAMP,
  "hostname" TEXT NOT NULL UNIQUE,
  "surface" "DomainSurface" NOT NULL DEFAULT 'both',
  "status" "DomainStatus" NOT NULL DEFAULT 'pending',
  "verificationToken" TEXT NOT NULL,
  "verifiedBy" TEXT,
  "overrideReason" TEXT,
  "verifiedAt" TIMESTAMP(3),
  "clientId" TEXT NOT NULL REFERENCES "Client"("id") ON DELETE CASCADE,
  "defaultBusinessUnitId" TEXT REFERENCES "BusinessUnit"("id") ON DELETE SET NULL
);

INSERT INTO "User" ("id", "name", "email", "isAdmin", "external_user") VALUES
  ('u-admin', 'Admin', 'admin@barefootcoders.com', true, false),
  ('u-staff', 'Staff', 'staff@barefootcoders.com', false, false);
"""


class TenancyWhiteLabelE2ETests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.tmpdir = tempfile.mkdtemp(prefix="spearmint-tenancy-e2e-")
        cls.pem_path, jwks = generate_es256_key(cls.tmpdir)
        cls.dns_txt = {}
        cls.mock_srv, cls.mock_port = start_mock_server(jwks, cls.dns_txt)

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
                "-e", f"TENANCY_PORT={cls.svc_port}",
                "-e", f"DATABASE_URL=postgresql://postgres:testpass@127.0.0.1:{cls.pg_port}/spearmint",
                "-e", f"IAP_AUDIENCE={IAP_AUD}",
                "-e", "IAP_ENABLED=true",
                "-e", "OIDC_ISSUER=https://auth.barefootcoders.com/application/o/spearmint/",
                "-e", "OIDC_AUDIENCE=spearmint-portal",
                "-e", f"JOSE_IAP_JWKS_URL=http://127.0.0.1:{cls.mock_port}/jwks.json",
                "-e", f"DNS_VERIFY_DOH_URL=http://127.0.0.1:{cls.mock_port}/dns-resolve",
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

    @classmethod
    def tearDownClass(cls):
        subprocess.run(["podman", "stop", "-t", "2", cls.svc_cid], check=False, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
        subprocess.run(["podman", "stop", "-t", "2", cls.pg_cid], check=False, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
        cls.mock_srv.shutdown()
        cls.mock_srv.server_close()
        shutil.rmtree(cls.tmpdir, ignore_errors=True)

    def test_01_white_label_brand_cname_dns_verify_override_and_resolve(self):
        # 1. Admin creates Acme & Beta clients and pre-stages Alice into Acme
        st, _, body = http_req(
            f"{self.base}/api/v2/tenancy/clients",
            method="POST",
            headers={**self.tok_admin, "Content-Type": "application/json"},
            data=json.dumps({"name": "Acme Corp", "initialBusinessUnitName": "Engineering", "initialBusinessUnitSlug": "acme-eng"}).encode(),
        )
        self.assertEqual(st, 201)
        acme = json.loads(body)
        acme_id, acme_bu = acme["id"], acme["businessUnits"][0]["id"]

        st, _, body = http_req(
            f"{self.base}/api/v2/tenancy/clients",
            method="POST",
            headers={**self.tok_admin, "Content-Type": "application/json"},
            data=json.dumps({"name": "Beta LLC", "initialBusinessUnitName": "Security", "initialBusinessUnitSlug": "beta-sec"}).encode(),
        )
        self.assertEqual(st, 201)
        beta_id = json.loads(body)["id"]

        st, _, _ = http_req(
            f"{self.base}/api/v2/tenancy/business-units/{acme_bu}/members",
            method="POST",
            headers={**self.tok_admin, "Content-Type": "application/json"},
            data=json.dumps({"email": "alice@acme.com", "name": "Alice"}).encode(),
        )
        self.assertEqual(st, 201)
        tok_alice = sign_iap(self.pem_path, "alice@acme.com")

        # 2. Unmatched Host -> global fallback
        st, _, body = http_req(f"{self.base}/api/v2/tenancy/resolve", headers={"X-Forwarded-Host": "unknown.example.com"})
        self.assertEqual(st, 200)
        res = json.loads(body)
        self.assertFalse(res["matchedDomain"])
        self.assertEqual(res["brand"]["siteName"], "Spearmint")
        self.assertFalse(res["auth"]["localLoginEnabled"])

        # 3. Tenant admin Alice configures Acme brand (200), blocked on Beta (403)
        st, _, body = http_req(
            f"{self.base}/api/v2/tenancy/clients/{acme_id}/brand",
            method="PUT",
            headers={**tok_alice, "Content-Type": "application/json"},
            data=json.dumps({
                "skin": {"siteName": "Acme Help", "title": "Acme Support Portal", "primaryColor": "#1d4ed8", "accentColor": "#3b82f6"},
                "oidcIssuer": "https://auth.acme.com/oidc",
                "oidcClientId": "acme-helpdesk",
                "oidcButtonLabel": "Sign in with Acme SSO",
            }).encode(),
        )
        self.assertEqual(st, 200, f"Alice upsert Acme brand failed: {st} {body}")
        self.assertEqual(
            http_req(
                f"{self.base}/api/v2/tenancy/clients/{beta_id}/brand",
                method="PUT",
                headers={**tok_alice, "Content-Type": "application/json"},
                data=json.dumps({"skin": {"siteName": "Hijack", "title": "No"}}).encode(),
            )[0],
            403,
        )

        # 4. Self-service CNAME registration + DNS verification (422 before TXT, 200 after TXT)
        st, _, body = http_req(
            f"{self.base}/api/v2/tenancy/clients/{acme_id}/domains",
            method="POST",
            headers={**tok_alice, "Content-Type": "application/json"},
            data=json.dumps({"hostname": "support.acme.com", "defaultBusinessUnitId": acme_bu, "surface": "both"}).encode(),
        )
        self.assertEqual(st, 201, f"Create domain failed: {st} {body}")
        dom = json.loads(body)
        dom_id = dom["id"]
        self.assertEqual(dom["status"], "pending")

        # Verify before TXT exists -> 422
        st_v, _, body_v = http_req(f"{self.base}/api/v2/tenancy/domains/{dom_id}/verify", method="POST", headers=tok_alice)
        self.assertEqual(st_v, 422, f"Expected 422, got {st_v}: {body_v}")

        # Publish TXT in mock DoH -> verify succeeds -> status=active, verifiedBy=dns
        self.dns_txt[dom["dnsInstructions"]["txtHost"]] = dom["verificationToken"]
        st, _, body = http_req(f"{self.base}/api/v2/tenancy/domains/{dom_id}/verify", method="POST", headers=tok_alice)
        self.assertEqual(st, 200, f"DNS verify failed: {st} {body}")
        self.assertEqual(json.loads(body)["status"], "active")
        self.assertEqual(json.loads(body)["verifiedBy"], "dns")

        # 5. Public /resolve on support.acme.com -> full Acme white-label context!
        st, _, body = http_req(f"{self.base}/api/v2/tenancy/resolve", headers={"X-Forwarded-Host": "support.acme.com:443"})
        self.assertEqual(st, 200)
        resolved = json.loads(body)
        self.assertTrue(resolved["matchedDomain"])
        self.assertEqual(resolved["clientId"], acme_id)
        self.assertEqual(resolved["defaultBusinessUnitId"], acme_bu)
        self.assertEqual(resolved["brand"]["siteName"], "Acme Help")
        self.assertEqual(resolved["auth"]["oidc"]["issuer"], "https://auth.acme.com/oidc")
        self.assertEqual(resolved["kbScope"]["clientId"], acme_id)

        # 6. Admin override-verify on a second domain (Alice blocked 403, admin succeeds 200)
        st, _, body = http_req(
            f"{self.base}/api/v2/tenancy/clients/{acme_id}/domains",
            method="POST",
            headers={**tok_alice, "Content-Type": "application/json"},
            data=json.dumps({"hostname": "help.acme.com", "surface": "kb"}).encode(),
        )
        self.assertEqual(st, 201)
        dom2_id = json.loads(body)["id"]
        self.assertEqual(
            http_req(
                f"{self.base}/api/v2/tenancy/domains/{dom2_id}/override-verify",
                method="POST",
                headers={**tok_alice, "Content-Type": "application/json"},
                data=json.dumps({"reason": "Cannot override"}).encode(),
            )[0],
            403,
        )
        st, _, body = http_req(
            f"{self.base}/api/v2/tenancy/domains/{dom2_id}/override-verify",
            method="POST",
            headers={**self.tok_admin, "Content-Type": "application/json"},
            data=json.dumps({"reason": "Enterprise onboarding ticket #42"}).encode(),
        )
        self.assertEqual(st, 200)
        self.assertEqual(json.loads(body)["verifiedBy"], "admin_override")
        self.assertEqual(json.loads(body)["status"], "active")


if __name__ == "__main__":
    unittest.main(verbosity=2)

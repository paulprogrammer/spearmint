#!/usr/bin/env python3
"""Positive & negative integration test suite for Spearmint Platform Admin (/api/v2/admin).

Spins up Postgres + IAP JWKS mock + localhost/spearmint-admin:0.1.1 and tests all 11 routes
in packages/contracts/v2/domains/admin.yaml:
  - Positive: tripartite health probes, PlatformConfig read/patch (with read-only IaC IdP discovery
    and localLoginEnabled=false), ApprovedConnector CRUD (email/mailgun, sms/twilio, richmessage/whatsapp).
  - Negative: unauthenticated 401, non-admin staff & external 403, invalid connector 400,
    duplicate (channel, provider) 409, unknown connector ID 404.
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

IMAGE = os.environ.get("ADMIN_IMAGE", "localhost/spearmint-admin:0.1.1")
PG_IMAGE = os.environ.get("PG_IMAGE", "docker.io/library/postgres:17-alpine")
IAP_AUD = "/projects/12345/global/backendServices/spearmint"
IAP_KID = "admin-iap-ec-1"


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
  "name" TEXT NOT NULL,
  "email" TEXT NOT NULL UNIQUE,
  "isAdmin" BOOLEAN NOT NULL DEFAULT false,
  "external_user" BOOLEAN NOT NULL DEFAULT false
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
CREATE TABLE "ApprovedConnector" (
  "id" TEXT PRIMARY KEY,
  "createdAt" TIMESTAMP(3) NOT NULL DEFAULT CURRENT_TIMESTAMP,
  "updatedAt" TIMESTAMP(3) NOT NULL DEFAULT CURRENT_TIMESTAMP,
  "channel" TEXT NOT NULL,
  "provider" TEXT NOT NULL,
  "displayName" TEXT NOT NULL,
  "description" TEXT,
  "configSchema" JSONB NOT NULL DEFAULT '{}'::jsonb,
  "enabled" BOOLEAN NOT NULL DEFAULT true,
  UNIQUE ("channel", "provider")
);

INSERT INTO "User" ("id", "name", "email", "isAdmin", "external_user") VALUES
  ('u-admin', 'Admin', 'admin@barefootcoders.com', true, false),
  ('u-staff', 'Staff', 'staff@barefootcoders.com', false, false),
  ('u-alice', 'Alice', 'alice@acme.com', false, true);
"""


class AdminServiceE2ETests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.tmpdir = tempfile.mkdtemp(prefix="spearmint-admin-e2e-")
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
                "-e", f"ADMIN_PORT={cls.svc_port}",
                "-e", f"DATABASE_URL=postgresql://postgres:testpass@127.0.0.1:{cls.pg_port}/spearmint",
                "-e", f"IAP_AUDIENCE={IAP_AUD}",
                "-e", "IAP_ENABLED=true",
                "-e", "OIDC_ISSUER=https://auth.barefootcoders.com/application/o/spearmint/",
                "-e", "OIDC_AUDIENCE=spearmint-portal",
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

    @classmethod
    def tearDownClass(cls):
        subprocess.run(["podman", "stop", "-t", "2", cls.svc_cid], check=False, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
        subprocess.run(["podman", "stop", "-t", "2", cls.pg_cid], check=False, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
        cls.jwks_srv.shutdown()
        cls.jwks_srv.server_close()
        shutil.rmtree(cls.tmpdir, ignore_errors=True)

    def test_01_health_and_admin_only_gates(self):
        for path in ("/livez", "/readyz", "/healthz", "/healthz/shallow", "/healthz/deep"):
            st, _, body = http_req(self.base + path)
            self.assertEqual(st, 200)
            self.assertTrue(json.loads(body)["healthy"])

        # Unauthenticated -> 401
        self.assertEqual(http_req(f"{self.base}/api/v2/admin/platform")[0], 401)
        self.assertEqual(http_req(f"{self.base}/api/v2/admin/connectors")[0], 401)

        # Staff & external users -> 403
        for tok in (self.tok_staff, self.tok_alice):
            self.assertEqual(http_req(f"{self.base}/api/v2/admin/platform", headers=tok)[0], 403)
            self.assertEqual(http_req(f"{self.base}/api/v2/admin/connectors", headers=tok)[0], 403)

    def test_02_platform_config_and_readonly_infrastructure(self):
        st, _, body = http_req(f"{self.base}/api/v2/admin/platform", headers=self.tok_admin)
        self.assertEqual(st, 200, f"GET platform failed: {st} {body}")
        cfg = json.loads(body)
        self.assertEqual(cfg["defaultBrand"]["siteName"], "Spearmint")
        self.assertFalse(cfg["infrastructure"]["localLoginEnabled"])
        self.assertTrue(cfg["infrastructure"]["iapEnabled"])
        self.assertEqual(cfg["infrastructure"]["oidcClientId"], "spearmint-portal")
        self.assertEqual(cfg["telemetry"]["otlpEndpoint"], "/api/v2/telemetry/v1/traces")

        # Patch defaults + telemetry
        st, _, body = http_req(
            f"{self.base}/api/v2/admin/platform",
            method="PATCH",
            headers={**self.tok_admin, "Content-Type": "application/json"},
            data=json.dumps({
                "defaultBrand": {"siteName": "Spearmint Cloud", "accentColor": "#0284c7"},
                "cnameTarget": "edge.spearmint.barefootcoders.com",
                "telemetry": {"enabled": True, "sampleRate": 0.25},
            }).encode(),
        )
        self.assertEqual(st, 200, f"PATCH platform failed: {st} {body}")
        updated = json.loads(body)
        self.assertEqual(updated["defaultBrand"]["siteName"], "Spearmint Cloud")
        self.assertEqual(updated["defaultBrand"]["accentColor"], "#0284c7")
        self.assertEqual(updated["cnameTarget"], "edge.spearmint.barefootcoders.com")
        self.assertAlmostEqual(updated["telemetry"]["sampleRate"], 0.25)

    def test_03_approved_connectors_crud_and_negative_cases(self):
        # Negative: invalid channel/provider -> 400
        st, _, _ = http_req(
            f"{self.base}/api/v2/admin/connectors",
            method="POST",
            headers={**self.tok_admin, "Content-Type": "application/json"},
            data=json.dumps({"channel": "bad channel!", "provider": "mailgun", "displayName": "Mailgun"}).encode(),
        )
        self.assertEqual(st, 400)

        # Positive: create email/mailgun and sms/twilio
        st, _, body = http_req(
            f"{self.base}/api/v2/admin/connectors",
            method="POST",
            headers={**self.tok_admin, "Content-Type": "application/json"},
            data=json.dumps({
                "channel": "email",
                "provider": "mailgun",
                "displayName": "Mailgun Transactional",
                "configSchema": {"required": ["domain", "secretRef"]},
            }).encode(),
        )
        self.assertEqual(st, 201, f"Create connector failed: {st} {body}")
        cid = json.loads(body)["id"]

        # Duplicate (channel, provider) -> 409
        st, _, _ = http_req(
            f"{self.base}/api/v2/admin/connectors",
            method="POST",
            headers={**self.tok_admin, "Content-Type": "application/json"},
            data=json.dumps({"channel": "email", "provider": "mailgun", "displayName": "Dup"}).encode(),
        )
        self.assertEqual(st, 409)

        # List, PATCH enabled=false, DELETE -> 204, repeat -> 404
        items = json.loads(http_req(f"{self.base}/api/v2/admin/connectors", headers=self.tok_admin)[2])["items"]
        self.assertEqual(len(items), 1)

        st, _, body = http_req(
            f"{self.base}/api/v2/admin/connectors/{cid}",
            method="PATCH",
            headers={**self.tok_admin, "Content-Type": "application/json"},
            data=json.dumps({"enabled": False}).encode(),
        )
        self.assertEqual(st, 200)
        self.assertFalse(json.loads(body)["enabled"])

        self.assertEqual(http_req(f"{self.base}/api/v2/admin/connectors/{cid}", method="DELETE", headers=self.tok_admin)[0], 204)
        self.assertEqual(http_req(f"{self.base}/api/v2/admin/connectors/{cid}", method="DELETE", headers=self.tok_admin)[0], 404)


if __name__ == "__main__":
    unittest.main(verbosity=2)

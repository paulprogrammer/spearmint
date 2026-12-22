#!/usr/bin/env python3
"""Cross-service integration test across Identity, Tenancy, and Storage (/api/v2).

Spins up all three llmlang microservices against one shared Postgres database,
fake-gcs-server, and an in-process IAP + Authentik OIDC mock IdP:
  - localhost/spearmint-identity:0.1.2  (/api/v2/identity)
  - localhost/spearmint-tenancy:0.1.6   (/api/v2/tenancy)
  - localhost/spearmint-storage:0.1.3   (/api/v2/storage)

Enforces and verifies:
  1. Valid identity enforcement (missing, tampered, expired, wrong-audience, unprovisioned tokens)
  2. Role tier boundaries (external vs staff vs admin) across tenancy and storage
  3. Fail-closed OIDC onboarding -> tenancy BU reconciliation -> cross-tenant storage isolation
  4. Immediate revocation: removing a user's BU membership in tenancy instantly revokes storage access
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

IDENTITY_IMAGE = os.environ.get("IDENTITY_IMAGE", "localhost/spearmint-identity:0.1.2")
TENANCY_IMAGE = os.environ.get("TENANCY_IMAGE", "localhost/spearmint-tenancy:0.1.6")
STORAGE_IMAGE = os.environ.get("STORAGE_IMAGE", "localhost/spearmint-storage:0.1.3")
KNOWLEDGE_IMAGE = os.environ.get("KNOWLEDGE_IMAGE", "localhost/spearmint-knowledge:0.1.1")
INTEGRATIONS_IMAGE = os.environ.get("INTEGRATIONS_IMAGE", "localhost/spearmint-integrations:0.1.2")
PG_IMAGE = os.environ.get("PG_IMAGE", "docker.io/library/postgres:17-alpine")
GCS_IMAGE = os.environ.get("GCS_IMAGE", "docker.io/fsouza/fake-gcs-server:latest")

BUCKET = "spearmint-attachments"
IAP_AUD = "/projects/12345/global/backendServices/spearmint"
OIDC_CLIENT_ID = "spearmint-portal"
IAP_KID = "xsvc-iap-ec-1"
OIDC_KID = "xsvc-oidc-ec-1"


def b64u(data: bytes) -> str:
    return base64.urlsafe_b64encode(data).rstrip(b"=").decode("ascii")


def free_port() -> int:
    with socket.socket() as s:
        s.bind(("127.0.0.1", 0))
        return s.getsockname()[1]


def generate_es256_key(tmpdir: str, name: str, kid: str):
    pem_path = os.path.join(tmpdir, f"{name}.pem")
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
        "kty": "EC",
        "crv": "P-256",
        "alg": "ES256",
        "use": "sig",
        "kid": kid,
        "x": b64u(x),
        "y": b64u(y),
    }


def generate_rsa_key(tmpdir: str) -> str:
    pem_path = os.path.join(tmpdir, "session_rsa.pem")
    subprocess.run(
        ["openssl", "genpkey", "-algorithm", "RSA", "-pkeyopt", "rsa_keygen_bits:2048", "-out", pem_path],
        check=True,
        stdout=subprocess.DEVNULL,
        stderr=subprocess.DEVNULL,
    )
    os.chmod(pem_path, 0o644)
    return pem_path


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


def sign_es256_jwt(pem_path: str, kid: str, claims: dict) -> str:
    hdr = b64u(json.dumps({"alg": "ES256", "typ": "JWT", "kid": kid}, separators=(",", ":")).encode())
    payload = b64u(json.dumps(claims, separators=(",", ":")).encode())
    signing_input = f"{hdr}.{payload}".encode("ascii")
    proc = subprocess.run(
        ["openssl", "dgst", "-sha256", "-sign", pem_path],
        input=signing_input,
        stdout=subprocess.PIPE,
        stderr=subprocess.PIPE,
        check=True,
    )
    return f"{hdr}.{payload}.{b64u(der_sig_to_raw_p256(proc.stdout))}"


class NoRedirect(urllib.request.HTTPRedirectHandler):
    def redirect_request(self, req, fp, code, msg, headers, newurl):
        return None


_OPENER = urllib.request.build_opener(NoRedirect())


def http_req(url: str, method="GET", headers=None, data=None):
    r = urllib.request.Request(url, method=method, headers=headers or {}, data=data)
    try:
        with _OPENER.open(r, timeout=10) as resp:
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


def build_multipart(field: str, filename: str, content_type: str, payload: bytes):
    boundary = "----SpearmintCrossSvcBoundary99"
    body = (
        f"--{boundary}\r\n"
        f'Content-Disposition: form-data; name="{field}"; filename="{filename}"\r\n'
        f"Content-Type: {content_type}\r\n\r\n"
    ).encode() + payload + f"\r\n--{boundary}--\r\n".encode()
    return f"multipart/form-data; boundary={boundary}", body


SCHEMA_SQL = """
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
CREATE TABLE "Role" (
  "id" TEXT PRIMARY KEY,
  "name" TEXT NOT NULL UNIQUE,
  "description" TEXT,
  "permissions" JSONB[],
  "isDefault" BOOLEAN NOT NULL DEFAULT false,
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
  "language" TEXT DEFAULT 'en',
  "notify_ticket_created" BOOLEAN NOT NULL DEFAULT true,
  "notify_ticket_status_changed" BOOLEAN NOT NULL DEFAULT true,
  "notify_ticket_comments" BOOLEAN NOT NULL DEFAULT true,
  "notify_ticket_assigned" BOOLEAN NOT NULL DEFAULT true,
  "firstLogin" BOOLEAN NOT NULL DEFAULT true,
  "external_user" BOOLEAN NOT NULL DEFAULT false
);
CREATE TABLE "_RoleToUser" (
  "A" TEXT NOT NULL REFERENCES "Role"("id") ON DELETE CASCADE,
  "B" TEXT NOT NULL REFERENCES "User"("id") ON DELETE CASCADE,
  UNIQUE ("A", "B")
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
  "title" TEXT NOT NULL,
  "email" TEXT,
  "businessUnitId" TEXT REFERENCES "BusinessUnit"("id") ON DELETE SET NULL,
  "isComplete" BOOLEAN NOT NULL DEFAULT false,
  "priority" TEXT NOT NULL DEFAULT 'Low',
  "fromImap" BOOLEAN NOT NULL DEFAULT false
);
CREATE TABLE "TicketFile" (
  "id" TEXT PRIMARY KEY,
  "createdAt" TIMESTAMP(3) NOT NULL DEFAULT CURRENT_TIMESTAMP,
  "filename" TEXT NOT NULL,
  "path" TEXT NOT NULL,
  "mime" TEXT NOT NULL,
  "encoding" TEXT NOT NULL,
  "size" INTEGER NOT NULL,
  "ticketId" TEXT NOT NULL REFERENCES "Ticket"("id") ON DELETE CASCADE,
  "userId" TEXT NOT NULL REFERENCES "User"("id") ON DELETE CASCADE
);
CREATE TABLE "knowledgeBase" (
  "id" TEXT PRIMARY KEY,
  "createdAt" TIMESTAMP(3) NOT NULL DEFAULT CURRENT_TIMESTAMP,
  "updatedAt" TIMESTAMP(3) NOT NULL DEFAULT CURRENT_TIMESTAMP,
  "title" TEXT NOT NULL,
  "slug" TEXT NOT NULL UNIQUE,
  "content" TEXT NOT NULL,
  "tags" TEXT[] NOT NULL DEFAULT ARRAY[]::TEXT[],
  "author" TEXT NOT NULL,
  "public" BOOLEAN NOT NULL DEFAULT false,
  "ticketId" TEXT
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

INSERT INTO "User" ("id", "name", "email", "isAdmin", "external_user", "firstLogin") VALUES
  ('u-staff', 'Support Staff', 'staff@barefootcoders.com', false, false, false);
"""


def start_mock_idp(iap_jwk: dict, oidc_jwk: dict, oidc_pem: str):
    code_map = {}

    class Handler(http.server.BaseHTTPRequestHandler):
        def do_GET(self):
            base = f"http://127.0.0.1:{self.server.server_address[1]}"
            if self.path == "/iap/jwks.json":
                body = json.dumps({"keys": [iap_jwk]}).encode()
            elif self.path == "/oidc/.well-known/openid-configuration":
                body = json.dumps(
                    {
                        "issuer": f"{base}/oidc",
                        "jwks_uri": f"{base}/oidc/jwks.json",
                        "token_endpoint": f"{base}/oidc/token",
                    }
                ).encode()
            elif self.path == "/oidc/jwks.json":
                body = json.dumps({"keys": [oidc_jwk]}).encode()
            elif self.path.startswith("/computeMetadata/v1/instance/service-accounts/default/token"):
                body = json.dumps({"access_token": "fake-gcs-token", "expires_in": 3600, "token_type": "Bearer"}).encode()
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

        def do_POST(self):
            if self.path != "/oidc/token":
                self.send_response(404)
                self.end_headers()
                return
            length = int(self.headers.get("Content-Length", "0"))
            params = urllib.parse.parse_qs(self.rfile.read(length).decode())
            code = params.get("code", [""])[0]
            if code not in code_map:
                self.send_response(400)
                self.end_headers()
                return
            base = f"http://127.0.0.1:{self.server.server_address[1]}"
            now = int(time.time())
            claims = {
                "iss": f"{base}/oidc",
                "aud": OIDC_CLIENT_ID,
                "iat": now - 5,
                "exp": now + 300,
                **code_map[code],
            }
            id_tok = sign_es256_jwt(oidc_pem, OIDC_KID, claims)
            body = json.dumps({"id_token": id_tok, "access_token": id_tok, "token_type": "Bearer"}).encode()
            self.send_response(200)
            self.send_header("Content-Type", "application/json")
            self.send_header("Content-Length", str(len(body)))
            self.end_headers()
            self.wfile.write(body)

        def log_message(self, fmt, *args):
            pass

    srv = http.server.ThreadingHTTPServer(("127.0.0.1", 0), Handler)
    threading.Thread(target=srv.serve_forever, daemon=True).start()
    return srv, srv.server_address[1], code_map


class CrossServiceIdentityScopingTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.containers = []
        cls.tmpdir = tempfile.mkdtemp(prefix="spearmint-xsvc-e2e-")
        cls.iap_pem, iap_jwk = generate_es256_key(cls.tmpdir, "iap", IAP_KID)
        cls.oidc_pem, oidc_jwk = generate_es256_key(cls.tmpdir, "oidc", OIDC_KID)
        cls.rogue_pem, _ = generate_es256_key(cls.tmpdir, "rogue", OIDC_KID)
        cls.rsa_pem = generate_rsa_key(cls.tmpdir)
        cls.idp_srv, cls.idp_port, cls.code_map = start_mock_idp(iap_jwk, oidc_jwk, cls.oidc_pem)
        idp_base = f"http://127.0.0.1:{cls.idp_port}"
        cls.oidc_issuer = f"{idp_base}/oidc"

        # 1. Shared Postgres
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
        cls.containers.append(cls.pg_cid)

        # 2. fake-gcs-server
        cls.gcs_port = free_port()
        cls.gcs_cid = subprocess.check_output(
            [
                "podman", "run", "-d", "--rm", "--network", "host",
                GCS_IMAGE, "-scheme", "http", "-port", str(cls.gcs_port),
                "-external-url", f"http://127.0.0.1:{cls.gcs_port}",
            ],
            text=True,
        ).strip()
        cls.containers.append(cls.gcs_cid)

        wait_tcp("127.0.0.1", cls.pg_port)
        wait_tcp("127.0.0.1", cls.gcs_port)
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
        st, _, body = http_req(
            f"http://127.0.0.1:{cls.gcs_port}/storage/v1/b",
            method="POST",
            headers={"Content-Type": "application/json"},
            data=json.dumps({"name": BUCKET}).encode(),
        )
        assert st in (200, 201), f"Bucket create failed: {st} {body}"

        db_url = f"postgresql://postgres:testpass@127.0.0.1:{cls.pg_port}/spearmint"
        common_auth_env = [
            "-e", f"DATABASE_URL={db_url}",
            "-e", f"IAP_AUDIENCE={IAP_AUD}",
            "-e", f"JOSE_IAP_JWKS_URL={idp_base}/iap/jwks.json",
            "-e", f"OIDC_ISSUER={cls.oidc_issuer}",
            "-e", f"OIDC_AUDIENCE={OIDC_CLIENT_ID}",
            "-e", "JOSE_ALLOW_INSECURE_HTTP=1",
            "-e", "LLM_FETCH_ALLOW_PRIVATE_NET=1",
        ]

        # 3. Identity service
        cls.id_port = free_port()
        cls.containers.append(
            subprocess.check_output(
                [
                    "podman", "run", "-d", "--rm", "--network", "host",
                    "-v", f"{cls.rsa_pem}:/etc/spearmint/session.pem:ro,Z",
                    *common_auth_env,
                    "-e", f"IDENTITY_PORT={cls.id_port}",
                    "-e", "IAP_ENABLED=true",
                    "-e", "IAP_ALLOWED_DOMAINS=barefootcoders.com",
                    "-e", "OIDC_ENABLED=true",
                    "-e", f"OIDC_TOKEN_URL={idp_base}/oidc/token",
                    "-e", "OIDC_REDIRECT_URI=https://tickets.barefootcoders.com/auth/callback",
                    "-e", "SESSION_SIGNING_KEY_FILE=/etc/spearmint/session.pem",
                    IDENTITY_IMAGE,
                ],
                text=True,
            ).strip()
        )

        # 4. Tenancy service
        cls.ten_port = free_port()
        cls.containers.append(
            subprocess.check_output(
                [
                    "podman", "run", "-d", "--rm", "--network", "host",
                    *common_auth_env,
                    "-e", f"TENANCY_PORT={cls.ten_port}",
                    TENANCY_IMAGE,
                ],
                text=True,
            ).strip()
        )

        # 5. Storage service
        cls.st_port = free_port()
        cls.containers.append(
            subprocess.check_output(
                [
                    "podman", "run", "-d", "--rm", "--network", "host",
                    *common_auth_env,
                    "-e", f"STORAGE_PORT={cls.st_port}",
                    "-e", f"STORAGE_URL=gs://{BUCKET}/uploads",
                    "-e", f"STORE_GCS_ENDPOINT=http://127.0.0.1:{cls.gcs_port}",
                    "-e", f"GCE_METADATA_HOST=127.0.0.1:{cls.idp_port}",
                    STORAGE_IMAGE,
                ],
                text=True,
            ).strip()
        )

        # 6. Knowledge service
        cls.kb_port = free_port()
        cls.containers.append(
            subprocess.check_output(
                [
                    "podman", "run", "-d", "--rm", "--network", "host",
                    *common_auth_env,
                    "-e", f"KNOWLEDGE_PORT={cls.kb_port}",
                    KNOWLEDGE_IMAGE,
                ],
                text=True,
            ).strip()
        )

        # 7. Integrations service
        cls.int_port = free_port()
        cls.containers.append(
            subprocess.check_output(
                [
                    "podman", "run", "-d", "--rm", "--network", "host",
                    *common_auth_env,
                    "-e", f"INTEGRATIONS_PORT={cls.int_port}",
                    INTEGRATIONS_IMAGE,
                ],
                text=True,
            ).strip()
        )

        wait_tcp("127.0.0.1", cls.id_port)
        wait_tcp("127.0.0.1", cls.ten_port)
        wait_tcp("127.0.0.1", cls.st_port)
        wait_tcp("127.0.0.1", cls.kb_port)
        wait_tcp("127.0.0.1", cls.int_port)

        cls.id_base = f"http://127.0.0.1:{cls.id_port}"
        cls.ten_base = f"http://127.0.0.1:{cls.ten_port}"
        cls.st_base = f"http://127.0.0.1:{cls.st_port}"
        cls.kb_base = f"http://127.0.0.1:{cls.kb_port}"
        cls.int_base = f"http://127.0.0.1:{cls.int_port}"

    @classmethod
    def tearDownClass(cls):
        for cid in reversed(cls.containers):
            subprocess.run(["podman", "stop", "-t", "2", cid], check=False, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
        cls.idp_srv.shutdown()
        cls.idp_srv.server_close()
        shutil.rmtree(cls.tmpdir, ignore_errors=True)

    def iap_hdr(self, email: str, aud: str = IAP_AUD, exp_offset: int = 300, pem: str = None) -> dict:
        now = int(time.time())
        tok = sign_es256_jwt(
            pem or self.iap_pem,
            IAP_KID,
            {"iss": "https://cloud.google.com/iap", "aud": aud, "sub": f"iap:{email}", "email": email, "iat": now - 10, "exp": now + exp_offset},
        )
        return {"x-goog-iap-jwt-assertion": tok}

    def oidc_bearer(self, email: str, aud: str = OIDC_CLIENT_ID, exp_offset: int = 300, pem: str = None) -> dict:
        now = int(time.time())
        tok = sign_es256_jwt(
            pem or self.oidc_pem,
            OIDC_KID,
            {"iss": self.oidc_issuer, "aud": aud, "sub": f"oidc:{email}", "email": email, "iat": now - 10, "exp": now + exp_offset},
        )
        return {"Authorization": f"Bearer {tok}"}

    def psql(self, sql: str) -> str:
        return subprocess.check_output(
            ["podman", "exec", self.pg_cid, "psql", "-h", "127.0.0.1", "-p", str(self.pg_port), "-U", "postgres", "-d", "spearmint", "-tA", "-c", sql],
            text=True,
        ).strip()

    def test_01_invalid_and_unprovisioned_identities_rejected_everywhere(self):
        """Missing, tampered, expired, wrong-audience, and unprovisioned tokens must be rejected by both tenancy and storage."""
        targets = [
            f"{self.ten_base}/api/v2/tenancy/clients",
            f"{self.st_base}/api/v2/storage/tickets/t-any/files",
            f"{self.kb_base}/api/v2/knowledge/articles",
            f"{self.kb_base}/api/v2/knowledge/notebooks",
            f"{self.int_base}/api/v2/integrations/email-sources",
            f"{self.int_base}/api/v2/integrations/webhooks",
            f"{self.int_base}/api/v2/integrations/notifications",
        ]
        bad_headers = [
            ("missing", {}),
            ("malformed_bearer", {"Authorization": "Bearer not-a-jwt"}),
            ("rogue_signature", self.oidc_bearer("staff@barefootcoders.com", pem=self.rogue_pem)),
            ("expired_oidc", self.oidc_bearer("staff@barefootcoders.com", exp_offset=-120)),
            ("wrong_audience", self.oidc_bearer("staff@barefootcoders.com", aud="wrong-client-id")),
        ]
        for url in targets:
            for label, hdrs in bad_headers:
                st, rh, body = http_req(url, headers=hdrs)
                self.assertEqual(st, 401, f"{label} on {url} expected 401, got {st}: {body}")
                self.assertIn("application/problem+json", rh.get("Content-Type", ""))

            # Valid signature for an email NOT provisioned in Postgres -> 403
            st, rh, body = http_req(url, headers=self.oidc_bearer("ghost@nowhere.com"))
            self.assertEqual(st, 403, f"unprovisioned on {url} expected 403, got {st}: {body}")
            self.assertIn("application/problem+json", rh.get("Content-Type", ""))

    def test_02_end_to_end_identity_tenancy_storage_scoping_and_revocation(self):
        """Full cross-service flow: IAP admin bootstrap -> tenancy provisioning -> OIDC onboarding -> storage isolation -> live revocation."""
        # 1. Admin bootstraps via Identity /auth/iap/login
        hdr_admin = self.iap_hdr("admin@barefootcoders.com")
        hdr_staff = self.iap_hdr("staff@barefootcoders.com")
        st, _, _ = http_req(f"{self.id_base}/api/v2/identity/auth/iap/login", headers=hdr_admin)
        self.assertEqual(st, 302)

        # 2. Non-admin staff can read tenancy, but cannot create clients (403)
        st, _, _ = http_req(f"{self.ten_base}/api/v2/tenancy/clients", headers=hdr_staff)
        self.assertEqual(st, 200)
        st, _, _ = http_req(
            f"{self.ten_base}/api/v2/tenancy/clients",
            method="POST",
            headers={**hdr_staff, "Content-Type": "application/json"},
            data=json.dumps({"name": "Blocked", "initialBusinessUnitName": "Main"}).encode(),
        )
        self.assertEqual(st, 403)

        # 3. Admin creates two isolated tenants (Acme with two BUs + Beta with one BU) via Tenancy service
        st, _, body = http_req(
            f"{self.ten_base}/api/v2/tenancy/clients",
            method="POST",
            headers={**hdr_admin, "Content-Type": "application/json"},
            data=json.dumps({"name": "Acme Corp", "initialBusinessUnitName": "Engineering", "initialBusinessUnitSlug": "acme-eng"}).encode(),
        )
        self.assertEqual(st, 201, f"Create Acme failed: {st} {body}")
        acme = json.loads(body)
        acme_client_id = acme["id"]
        bu_acme = acme["businessUnits"][0]["id"]

        st, _, body = http_req(
            f"{self.ten_base}/api/v2/tenancy/clients/{acme_client_id}/business-units",
            method="POST",
            headers={**hdr_admin, "Content-Type": "application/json"},
            data=json.dumps({"name": "Operations", "slug": "acme-ops"}).encode(),
        )
        self.assertEqual(st, 201, f"Create Acme Ops BU failed: {st} {body}")
        bu_acme_ops = json.loads(body)["id"]

        st, _, body = http_req(
            f"{self.ten_base}/api/v2/tenancy/clients",
            method="POST",
            headers={**hdr_admin, "Content-Type": "application/json"},
            data=json.dumps({"name": "Beta LLC", "initialBusinessUnitName": "Operations", "initialBusinessUnitSlug": "beta-ops"}).encode(),
        )
        self.assertEqual(st, 201, f"Create Beta failed: {st} {body}")
        bu_beta = json.loads(body)["businessUnits"][0]["id"]

        # Seed one ticket in each tenant's Business Unit
        self.psql(f"INSERT INTO \"Ticket\" (\"id\", \"title\", \"businessUnitId\") VALUES ('t-acme', 'Acme issue', '{bu_acme}'), ('t-beta', 'Beta issue', '{bu_beta}');")

        # 4. Unassigned external user fails closed in Identity -> still blocked on Tenancy & Storage
        self.code_map["code-nobody"] = {"sub": "oidc:nobody", "email": "nobody@external.io", "groups": ["bu:unknown"]}
        st, _, body = http_req(
            f"{self.id_base}/api/v2/identity/auth/oidc/callback",
            method="POST",
            headers={"Content-Type": "application/json"},
            data=json.dumps({"code": "code-nobody", "state": "s0"}).encode(),
        )
        self.assertEqual(st, 403)
        self.assertEqual(json.loads(body)["code"], "no_business_unit")
        hdr_nobody = self.oidc_bearer("nobody@external.io")
        self.assertEqual(http_req(f"{self.ten_base}/api/v2/tenancy/clients", headers=hdr_nobody)[0], 403)
        self.assertEqual(http_req(f"{self.st_base}/api/v2/storage/tickets/t-acme/files", headers=hdr_nobody)[0], 403)

        # 5. Alice onboards via OIDC with bu:acme-eng; Carol (same tenant, different BU) via bu:acme-ops;
        #    Bob (different tenant) is pre-staged manually in beta-ops via Tenancy
        self.code_map["code-alice"] = {"sub": "oidc:alice", "email": "alice@acme.com", "name": "Alice", "groups": ["bu:acme-eng"]}
        st, _, body = http_req(
            f"{self.id_base}/api/v2/identity/auth/oidc/callback",
            method="POST",
            headers={"Content-Type": "application/json"},
            data=json.dumps({"code": "code-alice", "state": "s1"}).encode(),
        )
        self.assertEqual(st, 200, f"Alice OIDC failed: {st} {body}")
        self.assertEqual([b["slug"] for b in json.loads(body)["user"]["businessUnits"]], ["acme-eng"])

        self.code_map["code-carol"] = {"sub": "oidc:carol", "email": "carol@acme.com", "name": "Carol", "groups": ["bu:acme-ops"]}
        st, _, body = http_req(
            f"{self.id_base}/api/v2/identity/auth/oidc/callback",
            method="POST",
            headers={"Content-Type": "application/json"},
            data=json.dumps({"code": "code-carol", "state": "s2"}).encode(),
        )
        self.assertEqual(st, 200, f"Carol OIDC failed: {st} {body}")
        self.assertEqual([b["slug"] for b in json.loads(body)["user"]["businessUnits"]], ["acme-ops"])

        st, _, body = http_req(
            f"{self.ten_base}/api/v2/tenancy/business-units/{bu_beta}/members",
            method="POST",
            headers={**hdr_admin, "Content-Type": "application/json"},
            data=json.dumps({"email": "bob@beta.com", "name": "Bob"}).encode(),
        )
        self.assertEqual(st, 201, f"Pre-stage Bob failed: {st} {body}")
        bob_id = json.loads(body)["userId"]

        hdr_alice = self.oidc_bearer("alice@acme.com")
        hdr_carol = self.oidc_bearer("carol@acme.com")
        hdr_bob = self.oidc_bearer("bob@beta.com")

        # 6. External users cannot access Tenancy admin/staff endpoints
        self.assertEqual(http_req(f"{self.ten_base}/api/v2/tenancy/clients", headers=hdr_alice)[0], 403)
        self.assertEqual(http_req(f"{self.ten_base}/api/v2/tenancy/clients", headers=hdr_bob)[0], 403)

        # 7. Storage isolation:
        #    - Cross-tenant (Bob on Acme, Alice on Beta) -> 404 (no existence leak)
        #    - Same-tenant, different BU (Carol in Acme Ops on Acme Eng) -> 403
        acme_bytes = b"ACME-CONFIDENTIAL-" + os.urandom(512)
        ct, mbody = build_multipart("file", "acme-report.bin", "application/octet-stream", acme_bytes)
        st, _, body = http_req(
            f"{self.st_base}/api/v2/storage/tickets/t-acme/files",
            method="POST",
            headers={**hdr_alice, "Content-Type": ct},
            data=mbody,
        )
        self.assertEqual(st, 201, f"Alice upload failed: {st} {body}")
        acme_file_id = json.loads(body)["id"]

        # Cross-tenant Bob gets 404 (does not leak existence of Acme's ticket or file)
        self.assertEqual(http_req(f"{self.st_base}/api/v2/storage/tickets/t-acme/files", headers=hdr_bob)[0], 404)
        self.assertEqual(http_req(f"{self.st_base}/api/v2/storage/tickets/t-acme/files", method="POST", headers={**hdr_bob, "Content-Type": ct}, data=mbody)[0], 404)
        self.assertEqual(http_req(f"{self.st_base}/api/v2/storage/files/{acme_file_id}/download", headers=hdr_bob)[0], 404)

        # Same-tenant, different-BU Carol (Acme Ops) gets 403 on Acme Eng's ticket & file
        self.assertEqual(http_req(f"{self.st_base}/api/v2/storage/tickets/t-acme/files", headers=hdr_carol)[0], 403)
        self.assertEqual(http_req(f"{self.st_base}/api/v2/storage/tickets/t-acme/files", method="POST", headers={**hdr_carol, "Content-Type": ct}, data=mbody)[0], 403)
        self.assertEqual(http_req(f"{self.st_base}/api/v2/storage/files/{acme_file_id}/download", headers=hdr_carol)[0], 403)

        # Cross-tenant Alice gets 404 on Beta's ticket, but downloads her own file cleanly
        self.assertEqual(http_req(f"{self.st_base}/api/v2/storage/tickets/t-beta/files", headers=hdr_alice)[0], 404)
        st, _, dl = http_req(f"{self.st_base}/api/v2/storage/files/{acme_file_id}/download", headers=hdr_alice)
        self.assertEqual(st, 200)
        self.assertEqual(dl, acme_bytes)

        # Bob accesses his own tenant's ticket (200)
        self.assertEqual(http_req(f"{self.st_base}/api/v2/storage/tickets/t-beta/files", headers=hdr_bob)[0], 200)

        # 8. Live revocation: Admin removes Bob from beta-ops in Tenancy -> Bob has 0 active BUs -> 404 on Storage
        st, _, _ = http_req(
            f"{self.ten_base}/api/v2/tenancy/business-units/{bu_beta}/members/{bob_id}",
            method="DELETE",
            headers=hdr_admin,
        )
        self.assertEqual(st, 204)
        self.assertEqual(http_req(f"{self.st_base}/api/v2/storage/tickets/t-beta/files", headers=hdr_bob)[0], 404)

        # 9. External Alice cannot delete attachment (403); internal staff can delete across tenants (204)
        self.assertEqual(http_req(f"{self.st_base}/api/v2/storage/files/{acme_file_id}", method="DELETE", headers=hdr_alice)[0], 403)
        self.assertEqual(http_req(f"{self.st_base}/api/v2/storage/files/{acme_file_id}", method="DELETE", headers=hdr_staff)[0], 204)

        # 10. Knowledge service: external Alice blocked from staff KB/notebooks (403); staff publishes article -> public 200;
        #     personal notebooks stay isolated between admin and staff
        self.assertEqual(http_req(f"{self.kb_base}/api/v2/knowledge/articles", headers=hdr_alice)[0], 403)
        self.assertEqual(http_req(f"{self.kb_base}/api/v2/knowledge/notebooks", headers=hdr_alice)[0], 403)
        st, _, body = http_req(
            f"{self.kb_base}/api/v2/knowledge/articles",
            method="POST",
            headers={**hdr_staff, "Content-Type": "application/json"},
            data=json.dumps({"title": "SSO Troubleshooting", "body": "Clear cookies", "published": False}).encode(),
        )
        self.assertEqual(st, 201)
        art_id = json.loads(body)["id"]
        self.assertEqual(http_req(f"{self.kb_base}/api/v2/knowledge/public/articles/sso-troubleshooting")[0], 404)
        self.assertEqual(
            http_req(
                f"{self.kb_base}/api/v2/knowledge/articles/{art_id}",
                method="PATCH",
                headers={**hdr_staff, "Content-Type": "application/json"},
                data=json.dumps({"published": True}).encode(),
            )[0],
            200,
        )
        self.assertEqual(http_req(f"{self.kb_base}/api/v2/knowledge/public/articles/sso-troubleshooting")[0], 200)
        self.assertEqual(http_req(f"{self.kb_base}/api/v2/knowledge/articles/{art_id}", method="DELETE", headers=hdr_staff)[0], 403)
        self.assertEqual(http_req(f"{self.kb_base}/api/v2/knowledge/articles/{art_id}", method="DELETE", headers=hdr_admin)[0], 204)

        # 11. Integrations service: admin-only email sources & webhooks, plus per-user isolated notifications
        self.assertEqual(http_req(f"{self.int_base}/api/v2/integrations/email-sources", headers=hdr_staff)[0], 403)
        self.assertEqual(http_req(f"{self.int_base}/api/v2/integrations/webhooks", headers=hdr_alice)[0], 403)
        st, _, body = http_req(
            f"{self.int_base}/api/v2/integrations/email-sources",
            method="POST",
            headers={**hdr_admin, "Content-Type": "application/json"},
            data=json.dumps({"name": "Acme Support Mail", "provider": "gmail_api", "defaultBusinessUnitId": bu_acme}).encode(),
        )
        self.assertEqual(st, 201)
        src_id = json.loads(body)["id"]
        self.assertEqual(http_req(f"{self.int_base}/api/v2/integrations/email-sources/{src_id}/poll", method="POST", headers=hdr_admin)[0], 202)

        alice_uid = self.psql("SELECT \"id\" FROM \"User\" WHERE email = 'alice@acme.com'")
        self.psql(f"INSERT INTO \"notifications\" (\"id\", \"text\", \"read\", \"userId\", \"ticketId\") VALUES ('n-xsvc-1', 'Your Acme ticket was updated', false, '{alice_uid}', 't-acme');")
        # Cross-user Bob gets 404 trying to mark Alice's notification read; Alice sees unreadCount=1 -> 204 -> unreadCount=0
        self.assertEqual(http_req(f"{self.int_base}/api/v2/integrations/notifications/n-xsvc-1/read", method="POST", headers=hdr_bob)[0], 404)
        self.assertEqual(json.loads(http_req(f"{self.int_base}/api/v2/integrations/notifications", headers=hdr_alice)[2])["unreadCount"], 1)
        self.assertEqual(http_req(f"{self.int_base}/api/v2/integrations/notifications/n-xsvc-1/read", method="POST", headers=hdr_alice)[0], 204)
        self.assertEqual(json.loads(http_req(f"{self.int_base}/api/v2/integrations/notifications", headers=hdr_alice)[2])["unreadCount"], 0)


if __name__ == "__main__":
    unittest.main(verbosity=2)

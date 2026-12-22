#!/usr/bin/env python3
"""End-to-end integration test suite for Spearmint Identity (/api/v2/identity).

Spins up Postgres + an in-process mock IAP JWKS & Authentik OIDC IdP (discovery,
JWKS, and PKCE token endpoint) + localhost/spearmint-identity:0.1.3, and tests
every route and security invariant in packages/contracts/v2/domains/identity.yaml.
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

IMAGE = os.environ.get("IDENTITY_IMAGE", "localhost/spearmint-identity:0.1.3")
PG_IMAGE = os.environ.get("PG_IMAGE", "docker.io/library/postgres:17-alpine")
IAP_AUD = "/projects/12345/global/backendServices/spearmint"
OIDC_CLIENT_ID = "spearmint-portal"
IAP_KID = "test-iap-ec-1"
OIDC_KID = "test-oidc-ec-1"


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

INSERT INTO "Client" ("id", "name") VALUES ('c-acme', 'Acme Corp');
INSERT INTO "BusinessUnit" ("id", "clientId", "name", "slug") VALUES
  ('bu-eng', 'c-acme', 'Acme Engineering', 'acme-eng'),
  ('bu-ops', 'c-acme', 'Acme Operations', 'acme-ops');
INSERT INTO "Role" ("id", "name", "description", "permissions", "isDefault") VALUES
  ('r-default', 'Agent', 'Default support agent', ARRAY['"ticket::read"'::jsonb, '"ticket::update"'::jsonb], true);
INSERT INTO "User" ("id", "name", "email", "isAdmin", "external_user", "firstLogin") VALUES
  ('u-admin', 'Admin User', 'admin@barefootcoders.com', true, false, false),
  ('u-staff', 'Staff User', 'staff@barefootcoders.com', false, false, false);
"""


def start_mock_idp(iap_jwk: dict, oidc_jwk: dict, oidc_pem: str):
    code_map = {}  # code -> claims dict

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
            raw = self.rfile.read(length).decode()
            params = urllib.parse.parse_qs(raw)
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


class IdentityServiceE2ETests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.tmpdir = tempfile.mkdtemp(prefix="spearmint-identity-e2e-")
        cls.iap_pem, iap_jwk = generate_es256_key(cls.tmpdir, "iap", IAP_KID)
        cls.oidc_pem, oidc_jwk = generate_es256_key(cls.tmpdir, "oidc", OIDC_KID)
        cls.rsa_pem = generate_rsa_key(cls.tmpdir)
        cls.idp_srv, cls.idp_port, cls.code_map = start_mock_idp(iap_jwk, oidc_jwk, cls.oidc_pem)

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
            rc = subprocess.run(
                ["podman", "exec", cls.pg_cid, "pg_isready", "-h", "127.0.0.1", "-p", str(cls.pg_port), "-U", "postgres"],
                stdout=subprocess.DEVNULL,
                stderr=subprocess.DEVNULL,
            ).returncode
            if rc == 0:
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
        idp_base = f"http://127.0.0.1:{cls.idp_port}"
        cls.svc_cid = subprocess.check_output(
            [
                "podman", "run", "-d", "--rm", "--network", "host",
                "-v", f"{cls.rsa_pem}:/etc/spearmint/session.pem:ro,Z",
                "-e", f"IDENTITY_PORT={cls.svc_port}",
                "-e", f"DATABASE_URL=postgresql://postgres:testpass@127.0.0.1:{cls.pg_port}/spearmint",
                "-e", "LOCAL_LOGIN_ENABLED=false",
                "-e", "IAP_ENABLED=true",
                "-e", f"IAP_AUDIENCE={IAP_AUD}",
                "-e", "IAP_ALLOWED_DOMAINS=barefootcoders.com",
                "-e", "DASHBOARD_URL=https://tickets.barefootcoders.com/dashboard",
                "-e", f"JOSE_IAP_JWKS_URL={idp_base}/iap/jwks.json",
                "-e", "OIDC_ENABLED=true",
                "-e", f"OIDC_ISSUER={idp_base}/oidc",
                "-e", f"OIDC_AUDIENCE={OIDC_CLIENT_ID}",
                "-e", f"OIDC_TOKEN_URL={idp_base}/oidc/token",
                "-e", "OIDC_REDIRECT_URI=https://tickets.barefootcoders.com/auth/callback",
                "-e", f"OIDC_AUTHORIZATION_URL={idp_base}/oidc/authorize",
                "-e", "OIDC_BUTTON_LABEL=Sign in with Authentik",
                "-e", "JOSE_ALLOW_INSECURE_HTTP=1",
                "-e", "LLM_FETCH_ALLOW_PRIVATE_NET=1",
                "-e", "SESSION_SIGNING_KEY_FILE=/etc/spearmint/session.pem",
                IMAGE,
            ],
            text=True,
        ).strip()
        wait_tcp("127.0.0.1", cls.svc_port)
        cls.base = f"http://127.0.0.1:{cls.svc_port}"

    @classmethod
    def tearDownClass(cls):
        subprocess.run(["podman", "stop", "-t", "2", cls.svc_cid], check=False, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
        subprocess.run(["podman", "stop", "-t", "2", cls.pg_cid], check=False, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
        cls.idp_srv.shutdown()
        cls.idp_srv.server_close()
        shutil.rmtree(cls.tmpdir, ignore_errors=True)

    def iap_headers(self, email: str, name: str = "") -> dict:
        now = int(time.time())
        claims = {
            "iss": "https://cloud.google.com/iap",
            "aud": IAP_AUD,
            "sub": f"accounts.google.com:{email}",
            "email": email,
            "iat": now - 5,
            "exp": now + 300,
        }
        if name:
            claims["name"] = name
        return {"x-goog-iap-jwt-assertion": sign_es256_jwt(self.iap_pem, IAP_KID, claims)}

    def psql_scalar(self, sql: str) -> str:
        return subprocess.check_output(
            ["podman", "exec", self.pg_cid, "psql", "-h", "127.0.0.1", "-p", str(self.pg_port), "-U", "postgres", "-d", "spearmint", "-tA", "-c", sql],
            text=True,
        ).strip()

    def test_01_health_probes(self):
        for path in ("/livez", "/readyz", "/healthz", "/healthz/shallow", "/healthz/deep"):
            st, _, body = http_req(self.base + path)
            self.assertEqual(st, 200, f"{path} -> {st} {body}")
            self.assertTrue(json.loads(body)["healthy"])

    def test_02_auth_config_discovery(self):
        st, _, body = http_req(f"{self.base}/api/v2/identity/auth/config")
        self.assertEqual(st, 200)
        cfg = json.loads(body)
        self.assertFalse(cfg["localLoginEnabled"])
        self.assertTrue(cfg["iap"]["enabled"])
        self.assertEqual(cfg["iap"]["loginUrl"], "/api/v2/identity/auth/iap/login")
        self.assertTrue(cfg["oidc"]["enabled"])
        self.assertEqual(cfg["oidc"]["buttonLabel"], "Sign in with Authentik")

    def test_03_iap_login_domain_check_and_provisioning(self):
        # Missing assertion -> 401
        st, _, body = http_req(f"{self.base}/api/v2/identity/auth/iap/login")
        self.assertEqual(st, 401)
        self.assertEqual(json.loads(body)["code"], "missing_assertion")

        # Disallowed domain -> 403 domain_not_allowed
        st, _, body = http_req(f"{self.base}/api/v2/identity/auth/iap/login", headers=self.iap_headers("outsider@evil.com"))
        self.assertEqual(st, 403)
        self.assertEqual(json.loads(body)["code"], "domain_not_allowed")

        # Allowed staff domain -> 302 + RS256 session cookie + User row provisioned
        st, hdrs, _ = http_req(
            f"{self.base}/api/v2/identity/auth/iap/login",
            headers=self.iap_headers("newstaff@barefootcoders.com", "New Staff"),
        )
        self.assertEqual(st, 302)
        self.assertEqual(hdrs.get("Location"), "https://tickets.barefootcoders.com/dashboard")
        cookie = hdrs.get("Set-Cookie", "")
        self.assertIn("session=", cookie)
        self.assertIn("HttpOnly", cookie)
        tok = cookie.split("session=", 1)[1].split(";", 1)[0]
        self.assertEqual(len(tok.split(".")), 3)
        self.assertEqual(self.psql_scalar("SELECT \"isAdmin\" FROM \"User\" WHERE email = 'newstaff@barefootcoders.com'"), "t")

    def test_04_oidc_callback_fail_closed_and_bu_reconciliation(self):
        # Missing code -> 400
        st, _, _ = http_req(
            f"{self.base}/api/v2/identity/auth/oidc/callback",
            method="POST",
            headers={"Content-Type": "application/json"},
            data=json.dumps({"state": "s1"}).encode(),
        )
        self.assertEqual(st, 400)

        # Unassigned external user -> 403 no_business_unit AND zero User row created
        self.code_map["code-unassigned"] = {"sub": "oidc-nobody", "email": "nobody@nowhere.com", "name": "Nobody", "groups": ["bu:does-not-exist"]}
        st, _, body = http_req(
            f"{self.base}/api/v2/identity/auth/oidc/callback",
            method="POST",
            headers={"Content-Type": "application/json"},
            data=json.dumps({"code": "code-unassigned", "state": "s1", "codeVerifier": "v1"}).encode(),
        )
        self.assertEqual(st, 403, f"Expected 403, got {st} {body}")
        self.assertEqual(json.loads(body)["code"], "no_business_unit")
        self.assertEqual(self.psql_scalar("SELECT count(*) FROM \"User\" WHERE email = 'nobody@nowhere.com'"), "0")

        # Valid external user with bu:acme-eng -> 200 AuthSessionResponse
        self.code_map["code-alice-1"] = {"sub": "oidc-alice", "email": "alice@acme.com", "name": "Alice Acme", "groups": ["bu:acme-eng"]}
        st, hdrs, body = http_req(
            f"{self.base}/api/v2/identity/auth/oidc/callback",
            method="POST",
            headers={"Content-Type": "application/json"},
            data=json.dumps({"code": "code-alice-1", "state": "s2", "codeVerifier": "v2"}).encode(),
        )
        self.assertEqual(st, 200, f"Expected 200, got {st} {body}")
        sess = json.loads(body)
        self.assertEqual(len(sess["token"].split(".")), 3)
        self.assertIn("expiresAt", sess)
        self.assertEqual(sess["user"]["email"], "alice@acme.com")
        self.assertTrue(sess["user"]["isExternal"])
        self.assertEqual([b["slug"] for b in sess["user"]["businessUnits"]], ["acme-eng"])
        self.assertIn("session=", hdrs.get("Set-Cookie", ""))

        # Add manual membership for bu-ops, then re-login with OIDC groups revoked -> manual preserved, oidc removed
        alice_id = sess["user"]["id"]
        self.psql_scalar(f"INSERT INTO \"UserBusinessUnit\" (\"userId\", \"businessUnitId\", \"source\") VALUES ('{alice_id}', 'bu-ops', 'manual')")
        self.code_map["code-alice-2"] = {"sub": "oidc-alice", "email": "alice@acme.com", "name": "Alice Acme", "groups": []}
        st, _, body = http_req(
            f"{self.base}/api/v2/identity/auth/oidc/callback",
            method="POST",
            headers={"Content-Type": "application/json"},
            data=json.dumps({"code": "code-alice-2", "state": "s3"}).encode(),
        )
        self.assertEqual(st, 200, f"Expected 200 (manual BU preserved), got {st} {body}")
        sess2 = json.loads(body)
        self.assertEqual([b["slug"] for b in sess2["user"]["businessUnits"]], ["acme-ops"])

    def test_05_logout_and_profile_lifecycle(self):
        tok_staff = self.iap_headers("staff@barefootcoders.com")
        st, _, body = http_req(f"{self.base}/api/v2/identity/profile", headers=tok_staff)
        self.assertEqual(st, 200)
        prof = json.loads(body)
        self.assertEqual(prof["email"], "staff@barefootcoders.com")
        self.assertEqual(prof["language"], "en")

        # Update profile
        st, _, body = http_req(
            f"{self.base}/api/v2/identity/profile",
            method="PATCH",
            headers={**tok_staff, "Content-Type": "application/json"},
            data=json.dumps({"name": "Staff Updated", "language": "es", "notifyTicketComments": False}).encode(),
        )
        self.assertEqual(st, 200)
        prof2 = json.loads(body)
        self.assertEqual(prof2["name"], "Staff Updated")
        self.assertEqual(prof2["language"], "es")

        # Logout clears cookie
        st, hdrs, _ = http_req(f"{self.base}/api/v2/identity/auth/logout", method="POST", headers=tok_staff)
        self.assertEqual(st, 204)
        self.assertIn("Max-Age=0", hdrs.get("Set-Cookie", ""))

    def test_06_users_and_roles_rbac(self):
        tok_admin = self.iap_headers("admin@barefootcoders.com")
        tok_staff = self.iap_headers("staff@barefootcoders.com")
        tok_alice = self.iap_headers("alice@acme.com")

        # External user blocked from staff endpoints
        st, _, _ = http_req(f"{self.base}/api/v2/identity/users", headers=tok_alice)
        self.assertEqual(st, 403)
        st, _, _ = http_req(f"{self.base}/api/v2/identity/roles", headers=tok_alice)
        self.assertEqual(st, 403)

        # Staff can list/get users and roles, but cannot mutate
        st, _, body = http_req(f"{self.base}/api/v2/identity/users", headers=tok_staff)
        self.assertEqual(st, 200)
        self.assertGreaterEqual(json.loads(body)["pageInfo"]["totalCount"], 2)

        st, _, body = http_req(f"{self.base}/api/v2/identity/users/u-staff", headers=tok_staff)
        self.assertEqual(st, 200)
        self.assertEqual(json.loads(body)["id"], "u-staff")

        st, _, _ = http_req(
            f"{self.base}/api/v2/identity/roles",
            method="POST",
            headers={**tok_staff, "Content-Type": "application/json"},
            data=json.dumps({"name": "Triage", "permissions": ["ticket::read"]}).encode(),
        )
        self.assertEqual(st, 403)

        # Admin creates role, duplicate returns 409, updates role
        st, _, body = http_req(
            f"{self.base}/api/v2/identity/roles",
            method="POST",
            headers={**tok_admin, "Content-Type": "application/json"},
            data=json.dumps({"name": "Triage", "description": "First-line", "permissions": ["ticket::read", "ticket::assign"]}).encode(),
        )
        self.assertEqual(st, 201, f"Create role failed: {st} {body}")
        role = json.loads(body)
        role_id = role["id"]
        self.assertEqual(role["permissions"], ["ticket::read", "ticket::assign"])

        st, _, _ = http_req(
            f"{self.base}/api/v2/identity/roles",
            method="POST",
            headers={**tok_admin, "Content-Type": "application/json"},
            data=json.dumps({"name": "Triage", "permissions": ["ticket::read"]}).encode(),
        )
        self.assertEqual(st, 409)

        st, _, body = http_req(
            f"{self.base}/api/v2/identity/roles/{role_id}",
            method="PATCH",
            headers={**tok_admin, "Content-Type": "application/json"},
            data=json.dumps({"permissions": ["ticket::read", "ticket::assign", "ticket::comment"]}).encode(),
        )
        self.assertEqual(st, 200)
        self.assertEqual(len(json.loads(body)["permissions"]), 3)

        # Admin assigns role to u-staff, verify via u-staff's /profile
        st, _, body = http_req(
            f"{self.base}/api/v2/identity/users/u-staff",
            method="PATCH",
            headers={**tok_admin, "Content-Type": "application/json"},
            data=json.dumps({"roleIds": [role_id, "r-default"]}).encode(),
        )
        self.assertEqual(st, 200)
        st, _, body = http_req(f"{self.base}/api/v2/identity/profile", headers=tok_staff)
        self.assertEqual(st, 200)
        self.assertEqual(json.loads(body)["roles"], ["Agent", "Triage"])

        # Cannot delete default role -> 409 default_role_protected
        st, _, body = http_req(f"{self.base}/api/v2/identity/roles/r-default", method="DELETE", headers=tok_admin)
        self.assertEqual(st, 409)
        self.assertEqual(json.loads(body)["code"], "default_role_protected")

        # Delete non-default role -> 204, repeat -> 404
        st, _, _ = http_req(f"{self.base}/api/v2/identity/roles/{role_id}", method="DELETE", headers=tok_admin)
        self.assertEqual(st, 204)
        st, _, _ = http_req(f"{self.base}/api/v2/identity/roles/{role_id}", method="DELETE", headers=tok_admin)
        self.assertEqual(st, 404)


if __name__ == "__main__":
    unittest.main(verbosity=2)

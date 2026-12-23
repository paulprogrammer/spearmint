#!/usr/bin/env python3
"""Full cartesian truth-table API E2E suite (positive + negative) for Spearmint v2.

Spins up real containerized microservices against a shared Postgres 17 database
(migrated with Prisma via spearmint-migrate) and an in-process IAP + OIDC ES256 mock IdP:
  - identity  (/api/v2/identity)
  - tenancy   (/api/v2/tenancy)
  - tickets   (/api/v2/tickets)
  - knowledge (/api/v2/knowledge)

Every truth-table cell runs inside unittest `self.subTest(...)` so failures pinpoint
exact (actor, action, target) coordinates without short-circuiting the remaining matrix.

Cartesian & Negative Matrices Covered:
  1. Auth Token Enforcement: 8 invalid/unprovisioned token states x 6 protected endpoints (48 negative cells)
  2. Portal Ticket Creation: 7 external personas x 7 target BUs (49 cells) + anon/unassigned/multi-BU-omitted
  3. Staff/Admin Ticket RBAC: 10 endpoints (incl. by-message) x 5 denied roles (50 negative cells) + spoofed headers
  4. Portal Ticket Read: 9 actors (7 external + staff + admin) x 14 tickets (126 cells)
  5. Portal Ticket Comment: 8 actors (7 external + anon) x 14 tickets (112 cells)
  6. Public Ticket Read: 9 Host/CNAME states x 14 tickets (126 cells) + live public toggle + cross-tenant Bearer
  7. Live State Transitions: BU transfer (no email bypass), BU deactivate/reactivate, Tenant deactivate, live revocation
  8. KB RBAC, Slugs & Visibility: 6 endpoints x 6 denied roles (36 negative cells), POST/PATCH per-tenant slug uniqueness,
     9 Host/CNAME states x 5 slugs (45 cells), live publish/unpublish, personal notebook isolation
  9. Admin & Staff Estate-Wide Views: estate, tenant, BU, portal, public viewContext + headers + metrics scoping
 10. Input Validation Negative Suite: 400/404/409 malformed, missing, and unknown-resource payloads across Tickets & KB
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

IDENTITY_IMAGE = os.environ.get("IDENTITY_IMAGE", "localhost/spearmint-identity:0.1.6")
TENANCY_IMAGE = os.environ.get("TENANCY_IMAGE", "localhost/spearmint-tenancy:0.1.11")
TICKETS_IMAGE = os.environ.get("TICKETS_IMAGE", "localhost/spearmint-tickets:0.1.10")
KNOWLEDGE_IMAGE = os.environ.get("KNOWLEDGE_IMAGE", "localhost/spearmint-knowledge:0.1.9")
MIGRATE_IMAGE = os.environ.get("MIGRATE_IMAGE", "localhost/spearmint-migrate:0.3.4")
PG_IMAGE = os.environ.get("PG_IMAGE", "docker.io/library/postgres:17-alpine")

IAP_AUD = "/projects/12345/global/backendServices/spearmint"
OIDC_CLIENT_ID = "spearmint-portal"
IAP_KID = "vis-iap-ec-1"
OIDC_KID = "vis-oidc-ec-1"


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
    if isinstance(data, (dict, list)):
        data = json.dumps(data).encode("utf-8")
        headers = {"Content-Type": "application/json", **(headers or {})}
    r = urllib.request.Request(url, method=method, headers=headers or {}, data=data)
    try:
        with _OPENER.open(r, timeout=10) as resp:
            return resp.status, {k.lower(): v for k, v in resp.headers.items()}, resp.read()
    except urllib.error.HTTPError as e:
        with e:
            return e.code, {k.lower(): v for k, v in e.headers.items()}, e.read()


def wait_tcp(host: str, port: int, timeout: float = 20.0):
    deadline = time.time() + timeout
    while time.time() < deadline:
        try:
            with socket.create_connection((host, port), timeout=0.3):
                return
        except OSError:
            time.sleep(0.1)
    raise RuntimeError(f"Timed out waiting for {host}:{port}")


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


class MultiTenantTruthTableE2ETests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.containers = []
        cls.cell_counts = {}
        cls.tmpdir = tempfile.mkdtemp(prefix="spearmint-truthtable-e2e-")
        cls.iap_pem, iap_jwk = generate_es256_key(cls.tmpdir, "iap", IAP_KID)
        cls.oidc_pem, oidc_jwk = generate_es256_key(cls.tmpdir, "oidc", OIDC_KID)
        cls.rogue_pem, _ = generate_es256_key(cls.tmpdir, "rogue", OIDC_KID)
        cls.rsa_pem = generate_rsa_key(cls.tmpdir)
        cls.idp_srv, cls.idp_port, cls.code_map = start_mock_idp(iap_jwk, oidc_jwk, cls.oidc_pem)
        idp_base = f"http://127.0.0.1:{cls.idp_port}"
        cls.oidc_issuer = f"{idp_base}/oidc"

        # 1. Shared Postgres 17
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
        wait_tcp("127.0.0.1", cls.pg_port)
        for _ in range(30):
            if subprocess.run(
                ["podman", "exec", cls.pg_cid, "pg_isready", "-h", "127.0.0.1", "-p", str(cls.pg_port), "-U", "postgres"],
                stdout=subprocess.DEVNULL,
                stderr=subprocess.DEVNULL,
            ).returncode == 0:
                break
            time.sleep(0.2)

        db_url = f"postgresql://postgres:testpass@127.0.0.1:{cls.pg_port}/spearmint"
        subprocess.run(
            ["podman", "run", "--rm", "--network", "host", "-e", f"DATABASE_URL={db_url}", MIGRATE_IMAGE],
            check=True,
            stdout=subprocess.DEVNULL,
        )

        # Seed internal non-admin support staff (admin will bootstrap via IAP login)
        cls.psql(
            """INSERT INTO "User" ("id", "name", "email", "password", "isAdmin", "external_user", "firstLogin", "createdAt", "updatedAt")
               VALUES ('u-staff', 'Support Staff', 'staff@barefootcoders.com', '!sso-only', false, false, false, NOW(), NOW())
               ON CONFLICT ("email") DO NOTHING;"""
        )

        common_auth_env = [
            "-e", f"DATABASE_URL={db_url}",
            "-e", f"IAP_AUDIENCE={IAP_AUD}",
            "-e", f"JOSE_IAP_JWKS_URL={idp_base}/iap/jwks.json",
            "-e", f"OIDC_ISSUER={cls.oidc_issuer}",
            "-e", f"OIDC_AUDIENCE={OIDC_CLIENT_ID}",
            "-e", "JOSE_ALLOW_INSECURE_HTTP=1",
            "-e", "LLM_FETCH_ALLOW_PRIVATE_NET=1",
        ]

        # 2-5. Identity, Tenancy, Tickets, Knowledge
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
        cls.ten_port = free_port()
        cls.containers.append(
            subprocess.check_output(
                ["podman", "run", "-d", "--rm", "--network", "host", *common_auth_env, "-e", f"TENANCY_PORT={cls.ten_port}", TENANCY_IMAGE],
                text=True,
            ).strip()
        )
        cls.tix_port = free_port()
        cls.containers.append(
            subprocess.check_output(
                ["podman", "run", "-d", "--rm", "--network", "host", *common_auth_env, "-e", f"TICKETS_PORT={cls.tix_port}", TICKETS_IMAGE],
                text=True,
            ).strip()
        )
        cls.kb_port = free_port()
        cls.containers.append(
            subprocess.check_output(
                ["podman", "run", "-d", "--rm", "--network", "host", *common_auth_env, "-e", f"KNOWLEDGE_PORT={cls.kb_port}", KNOWLEDGE_IMAGE],
                text=True,
            ).strip()
        )

        for port in (cls.id_port, cls.ten_port, cls.tix_port, cls.kb_port):
            wait_tcp("127.0.0.1", port)

        cls.id_base = f"http://127.0.0.1:{cls.id_port}"
        cls.ten_base = f"http://127.0.0.1:{cls.ten_port}"
        cls.tix_base = f"http://127.0.0.1:{cls.tix_port}"
        cls.kb_base = f"http://127.0.0.1:{cls.kb_port}"

        cls._provision_topology()

    @classmethod
    def tearDownClass(cls):
        total = sum(cls.cell_counts.values())
        print(f"\n[Truth-Table Summary] Total matrix cells verified: {total}", flush=True)
        for k, v in cls.cell_counts.items():
            print(f"  - {k}: {v} cells", flush=True)
        for cid in reversed(cls.containers):
            subprocess.run(["podman", "stop", "-t", "2", cid], check=False, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
        cls.idp_srv.shutdown()
        cls.idp_srv.server_close()
        shutil.rmtree(cls.tmpdir, ignore_errors=True)

    @classmethod
    def record_cell(cls, matrix_name: str):
        cls.cell_counts[matrix_name] = cls.cell_counts.get(matrix_name, 0) + 1

    @classmethod
    def psql(cls, sql: str) -> str:
        return subprocess.check_output(
            [
                "podman", "exec", cls.pg_cid, "psql",
                "-h", "127.0.0.1", "-p", str(cls.pg_port),
                "-U", "postgres", "-d", "spearmint",
                "-v", "ON_ERROR_STOP=1", "-tA", "-c", sql,
            ],
            text=True,
        ).strip()

    @classmethod
    def iap_hdr(cls, email: str, aud: str = IAP_AUD, exp_offset: int = 600, pem: str = None) -> dict:
        now = int(time.time())
        tok = sign_es256_jwt(
            pem or cls.iap_pem,
            IAP_KID,
            {"iss": "https://cloud.google.com/iap", "aud": aud, "sub": f"iap:{email}", "email": email, "iat": now - 10, "exp": now + exp_offset},
        )
        return {"x-goog-iap-jwt-assertion": tok}

    @classmethod
    def oidc_token(cls, email: str, aud: str = OIDC_CLIENT_ID, exp_offset: int = 600, pem: str = None) -> str:
        now = int(time.time())
        return sign_es256_jwt(
            pem or cls.oidc_pem,
            OIDC_KID,
            {"iss": cls.oidc_issuer, "aud": aud, "sub": f"oidc:{email}", "email": email, "iat": now - 10, "exp": now + exp_offset},
        )

    @classmethod
    def oidc_bearer(cls, email: str, aud: str = OIDC_CLIENT_ID, exp_offset: int = 600, pem: str = None) -> dict:
        return {"Authorization": f"Bearer {cls.oidc_token(email, aud=aud, exp_offset=exp_offset, pem=pem)}"}

    @classmethod
    def session_cookie(cls, email: str, aud: str = OIDC_CLIENT_ID, exp_offset: int = 600, pem: str = None) -> dict:
        return {"Cookie": f"session={cls.oidc_token(email, aud=aud, exp_offset=exp_offset, pem=pem)}"}

    @classmethod
    def _onboard_oidc(cls, code: str, email: str, name: str, groups: list[str]):
        cls.code_map[code] = {"sub": f"oidc:{email}", "email": email, "name": name, "groups": groups}
        st, _, body = http_req(
            f"{cls.id_base}/api/v2/identity/auth/oidc/callback",
            method="POST",
            data={"code": code, "state": f"st-{code}"},
        )
        return st, json.loads(body)

    @classmethod
    def _create_domain(cls, client_id: str, hostname: str, surface: str = "both", verify: bool = True, disable: bool = False):
        st, _, body = http_req(
            f"{cls.ten_base}/api/v2/tenancy/clients/{client_id}/domains",
            method="POST",
            headers=cls.hdr_admin,
            data={"hostname": hostname, "surface": surface},
        )
        assert st == 201, f"Domain create failed for {hostname}: {st} {body}"
        dom_id = json.loads(body)["id"]
        if verify:
            st, _, vbody = http_req(
                f"{cls.ten_base}/api/v2/tenancy/domains/{dom_id}/override-verify",
                method="POST",
                headers=cls.hdr_admin,
                data={"reason": "E2E test verification"},
            )
            assert st == 200, f"Domain verify failed for {hostname}: {st} {vbody}"
        if disable:
            cls.psql(f"UPDATE \"CustomDomain\" SET \"status\" = 'disabled' WHERE \"id\" = '{dom_id}';")
        return dom_id

    @classmethod
    def _provision_topology(cls):
        cls.hdr_admin = cls.iap_hdr("admin@barefootcoders.com")
        cls.hdr_staff = cls.iap_hdr("staff@barefootcoders.com")

        st, _, body = http_req(f"{cls.id_base}/api/v2/identity/auth/iap/login", headers=cls.hdr_admin)
        assert st == 302, f"Admin IAP bootstrap failed: {st} {body}"

        # Tenant 1: Acme Corp (acme-eng, acme-ops)
        st, _, body = http_req(
            f"{cls.ten_base}/api/v2/tenancy/clients",
            method="POST",
            headers=cls.hdr_admin,
            data={"name": "Acme Corp", "initialBusinessUnitName": "Engineering", "initialBusinessUnitSlug": "acme-eng"},
        )
        assert st == 201
        acme = json.loads(body)
        cls.c_acme = acme["id"]
        cls.bu_acme_eng = acme["businessUnits"][0]["id"]

        st, _, body = http_req(
            f"{cls.ten_base}/api/v2/tenancy/clients/{cls.c_acme}/business-units",
            method="POST",
            headers=cls.hdr_admin,
            data={"name": "Operations", "slug": "acme-ops"},
        )
        assert st == 201
        cls.bu_acme_ops = json.loads(body)["id"]
        cls._create_domain(cls.c_acme, "acme.example", surface="both", verify=True)
        cls._create_domain(cls.c_acme, "portal.acme.example", surface="portal", verify=True)
        cls._create_domain(cls.c_acme, "kb.acme.example", surface="kb", verify=True)
        cls._create_domain(cls.c_acme, "pending.acme.example", surface="both", verify=False)
        cls._create_domain(cls.c_acme, "disabled.acme.example", surface="both", verify=True, disable=True)

        # Tenant 2: Beta LLC (beta-sec, beta-billing)
        st, _, body = http_req(
            f"{cls.ten_base}/api/v2/tenancy/clients",
            method="POST",
            headers=cls.hdr_admin,
            data={"name": "Beta LLC", "initialBusinessUnitName": "Security", "initialBusinessUnitSlug": "beta-sec"},
        )
        assert st == 201
        beta = json.loads(body)
        cls.c_beta = beta["id"]
        cls.bu_beta_sec = beta["businessUnits"][0]["id"]

        st, _, body = http_req(
            f"{cls.ten_base}/api/v2/tenancy/clients/{cls.c_beta}/business-units",
            method="POST",
            headers=cls.hdr_admin,
            data={"name": "Billing", "slug": "beta-billing"},
        )
        assert st == 201
        cls.bu_beta_billing = json.loads(body)["id"]
        cls._create_domain(cls.c_beta, "beta.example", surface="both", verify=True)

        # Tenant 3: Public Sandbox (sandbox)
        st, _, body = http_req(
            f"{cls.ten_base}/api/v2/tenancy/clients",
            method="POST",
            headers=cls.hdr_admin,
            data={"name": "Public Sandbox", "initialBusinessUnitName": "General", "initialBusinessUnitSlug": "sandbox"},
        )
        assert st == 201
        sandbox = json.loads(body)
        cls.c_sandbox = sandbox["id"]
        cls.bu_sandbox = sandbox["businessUnits"][0]["id"]
        cls._create_domain(cls.c_sandbox, "public.example", surface="both", verify=True)

        # Tenant 4: Delta Co (active initially; deactivated live in test_05)
        st, _, body = http_req(
            f"{cls.ten_base}/api/v2/tenancy/clients",
            method="POST",
            headers=cls.hdr_admin,
            data={"name": "Delta Co", "initialBusinessUnitName": "Core", "initialBusinessUnitSlug": "delta-core"},
        )
        assert st == 201
        delta = json.loads(body)
        cls.c_delta = delta["id"]
        cls.bu_delta_core = delta["businessUnits"][0]["id"]
        cls._create_domain(cls.c_delta, "delta.example", surface="both", verify=True)

        # Onboard 7 external users via OIDC
        for code, email, name, groups, attr in [
            ("c-alice", "alice@acme.com", "Alice Acme", ["bu:acme-eng"], "u_alice"),
            ("c-carol", "carol@acme.com", "Carol Acme", ["bu:acme-ops"], "u_carol"),
            ("c-dana", "dana@acme.com", "Dana MultiBU", ["bu:acme-eng", "bu:acme-ops"], "u_dana"),
            ("c-bob", "bob@beta.io", "Bob Beta", ["bu:beta-sec"], "u_bob"),
            ("c-eve", "eve@beta.io", "Eve Beta", ["bu:beta-billing"], "u_eve"),
            ("c-guest", "guest@public.example", "General Public Guest", ["bu:sandbox"], "u_guest"),
            ("c-frank", "frank@delta.io", "Frank Delta", ["bu:delta-core"], "u_frank"),
        ]:
            st, resp = cls._onboard_oidc(code, email, name, groups)
            assert st == 200, f"OIDC onboard failed for {email}: {st} {resp}"
            setattr(cls, attr, resp["user"]["id"])

        cls.hdr_alice = cls.oidc_bearer("alice@acme.com")
        cls.hdr_carol = cls.oidc_bearer("carol@acme.com")
        cls.hdr_dana = cls.oidc_bearer("dana@acme.com")
        cls.hdr_bob = cls.oidc_bearer("bob@beta.io")
        cls.hdr_eve = cls.oidc_bearer("eve@beta.io")
        cls.hdr_guest = cls.oidc_bearer("guest@public.example")
        cls.hdr_frank = cls.oidc_bearer("frank@delta.io")

        # Structured topology tables for cartesian truth-table generation
        cls.bu_meta = {
            "acme-eng": {"id": cls.bu_acme_eng, "client": cls.c_acme},
            "acme-ops": {"id": cls.bu_acme_ops, "client": cls.c_acme},
            "beta-sec": {"id": cls.bu_beta_sec, "client": cls.c_beta},
            "beta-billing": {"id": cls.bu_beta_billing, "client": cls.c_beta},
            "sandbox": {"id": cls.bu_sandbox, "client": cls.c_sandbox},
            "delta-core": {"id": cls.bu_delta_core, "client": cls.c_delta},
        }
        cls.ext_users = {
            "alice": {"hdr": cls.hdr_alice, "client": cls.c_acme, "bus": {cls.bu_acme_eng}},
            "carol": {"hdr": cls.hdr_carol, "client": cls.c_acme, "bus": {cls.bu_acme_ops}},
            "dana": {"hdr": cls.hdr_dana, "client": cls.c_acme, "bus": {cls.bu_acme_eng, cls.bu_acme_ops}},
            "bob": {"hdr": cls.hdr_bob, "client": cls.c_beta, "bus": {cls.bu_beta_sec}},
            "eve": {"hdr": cls.hdr_eve, "client": cls.c_beta, "bus": {cls.bu_beta_billing}},
            "guest": {"hdr": cls.hdr_guest, "client": cls.c_sandbox, "bus": {cls.bu_sandbox}},
            "frank": {"hdr": cls.hdr_frank, "client": cls.c_delta, "bus": {cls.bu_delta_core}},
        }
        cls.hosts = {
            "acme-both": {"hdr": {"X-Forwarded-Host": "acme.example"}, "client": cls.c_acme, "portal_ok": True, "kb_ok": True},
            "acme-portal": {"hdr": {"X-Forwarded-Host": "portal.acme.example"}, "client": cls.c_acme, "portal_ok": True, "kb_ok": False},
            "acme-kb": {"hdr": {"X-Forwarded-Host": "kb.acme.example"}, "client": cls.c_acme, "portal_ok": False, "kb_ok": True},
            "acme-pending": {"hdr": {"X-Forwarded-Host": "pending.acme.example"}, "client": cls.c_acme, "portal_ok": False, "kb_ok": False},
            "acme-disabled": {"hdr": {"X-Forwarded-Host": "disabled.acme.example"}, "client": cls.c_acme, "portal_ok": False, "kb_ok": False},
            "beta-both": {"hdr": {"X-Forwarded-Host": "beta.example"}, "client": cls.c_beta, "portal_ok": True, "kb_ok": True},
            "public-both": {"hdr": {"X-Forwarded-Host": "public.example"}, "client": cls.c_sandbox, "portal_ok": True, "kb_ok": True},
            "delta-both": {"hdr": {"X-Forwarded-Host": "delta.example"}, "client": cls.c_delta, "portal_ok": True, "kb_ok": True},
            "unknown": {"hdr": {"X-Forwarded-Host": "unknown.example"}, "client": None, "portal_ok": False, "kb_ok": False},
        }

        cls.tickets = {}       # key -> ticket_id
        cls.ticket_meta = {}   # key -> {id, client, bu, public, hidden}
        cls.articles = {}      # key -> article_id

    def test_01_auth_token_enforcement_matrix(self):
        """Negative auth matrix: 8 invalid/unprovisioned token states x 6 protected endpoints = 48 cells."""
        protected_targets = [
            f"{self.tix_base}/api/v2/tickets",
            f"{self.tix_base}/api/v2/tickets/metrics",
            f"{self.tix_base}/api/v2/tickets/by-message/any-msg",
            f"{self.tix_base}/api/v2/tickets/portal",
            f"{self.kb_base}/api/v2/knowledge/articles",
            f"{self.kb_base}/api/v2/knowledge/notebooks",
        ]
        bad_tokens = [
            ("missing", {}, 401),
            ("malformed_bearer", {"Authorization": "Bearer not-a-jwt"}, 401),
            ("rogue_signature", self.oidc_bearer("alice@acme.com", pem=self.rogue_pem), 401),
            ("expired_oidc", self.oidc_bearer("alice@acme.com", exp_offset=-120), 401),
            ("wrong_oidc_aud", self.oidc_bearer("alice@acme.com", aud="wrong-client-id"), 401),
            ("expired_iap", self.iap_hdr("admin@barefootcoders.com", exp_offset=-120), 401),
            ("wrong_iap_aud", self.iap_hdr("admin@barefootcoders.com", aud="/projects/999/wrong"), 401),
            ("unprovisioned_user", self.oidc_bearer("ghost@unprovisioned.example"), 403),
        ]
        for url in protected_targets:
            for label, hdrs, expected_st in bad_tokens:
                self.record_cell("auth_token_negative")
                with self.subTest(endpoint=url.split("/api/v2/")[1], token=label):
                    st, rh, body = http_req(url, headers=hdrs)
                    self.assertEqual(st, expected_st, f"got {st}: {body}")
                    self.assertIn("application/problem+json", rh.get("content-type", ""))

    def test_02_portal_and_staff_ticket_creation_cartesian_matrix(self):
        """Cartesian portal creation matrix (7 users x 7 target BUs = 49 cells) + anon, unassigned, single-BU auto-resolve, and staff/admin fixtures."""
        # 1. Anonymous general public cannot create tickets on any route (405 Method Not Allowed on /public with Allow: GET)
        for label, url, hdrs, expected in [
            ("anon_public", f"{self.tix_base}/api/v2/tickets/public", self.hosts["acme-both"]["hdr"], 405),
            ("anon_portal", f"{self.tix_base}/api/v2/tickets/portal", {}, 401),
            ("anon_staff", f"{self.tix_base}/api/v2/tickets", {}, 401),
        ]:
            self.record_cell("ticket_create_anon_unassigned")
            with self.subTest(case=label):
                st, rh, _ = http_req(url, method="POST", headers=hdrs, data={"title": "Anon"})
                self.assertEqual(st, expected)
                if expected == 405:
                    self.assertEqual(rh.get("allow"), "GET")

        # 2. Unassigned general public OIDC user fails closed
        st, err = self._onboard_oidc("c-unassigned", "unassigned@nowhere.net", "Nobody", ["bu:nonexistent"])
        self.assertEqual(st, 403)
        self.assertEqual(err["code"], "no_business_unit")
        hdr_unassigned = self.oidc_bearer("unassigned@nowhere.net")
        for label, url in [("unassigned_portal", f"{self.tix_base}/api/v2/tickets/portal"), ("unassigned_staff", f"{self.tix_base}/api/v2/tickets")]:
            self.record_cell("ticket_create_anon_unassigned")
            with self.subTest(case=label):
                self.assertEqual(http_req(url, method="POST", headers=hdr_unassigned, data={"title": "Blocked"})[0], 403)

        # 3. Full cartesian portal creation matrix: 7 external users x (6 real BUs + 1 nonexistent BU) = 49 cells
        #    Allowed (201) -> cleaned up immediately by admin so fixture counts stay deterministic!
        target_bus = [(slug, meta["id"], meta["client"]) for slug, meta in self.bu_meta.items()] + [("nonexistent", "bu-does-not-exist", None)]
        for uname, umeta in self.ext_users.items():
            for bu_slug, bu_id, bu_client in target_bus:
                if bu_id in umeta["bus"]:
                    expected = 201
                elif bu_client == umeta["client"]:
                    expected = 403
                else:
                    expected = 404
                self.record_cell("portal_create_cartesian")
                with self.subTest(user=uname, target_bu=bu_slug, expected=expected):
                    st, _, body = http_req(
                        f"{self.tix_base}/api/v2/tickets/portal",
                        method="POST",
                        headers=umeta["hdr"],
                        data={"title": f"Matrix {uname}->{bu_slug}", "businessUnitId": bu_id},
                    )
                    self.assertEqual(st, expected, f"got {st}: {body}")
                    if st == 201:
                        created_id = json.loads(body)["id"]
                        self.assertEqual(http_req(f"{self.tix_base}/api/v2/tickets/{created_id}", method="DELETE", headers=self.hdr_admin)[0], 204)

        # 4. Single-BU auto-resolve (omitting businessUnitId -> 201) + Multi-BU omitting businessUnitId -> 400
        self.assertEqual(http_req(f"{self.tix_base}/api/v2/tickets/portal", method="POST", headers=self.hdr_dana, data={"title": "Ambiguous BU"})[0], 400)
        for key, uname, title, bu_slug in [
            ("acme_eng_alice", "alice", "Acme Eng: CI runner timeout", "acme-eng"),
            ("acme_ops_carol", "carol", "Acme Ops: Warehouse scanner offline", "acme-ops"),
            ("beta_sec_bob", "bob", "Beta Sec: SIEM alert tuning", "beta-sec"),
            ("beta_bill_eve", "eve", "Beta Billing: Q4 invoice discrepancy", "beta-billing"),
            ("sandbox_guest", "guest", "Public Sandbox: Trial onboarding question", "sandbox"),
            ("delta_frank", "frank", "Delta Core: Provisioning check", "delta-core"),
        ]:
            st, _, body = http_req(f"{self.tix_base}/api/v2/tickets/portal", method="POST", headers=self.ext_users[uname]["hdr"], data={"title": title, "detail": f"Detail for {key}"})
            self.assertEqual(st, 201, f"Failed {key}: {st} {body}")
            t = json.loads(body)
            self.assertEqual(t["businessUnit"]["slug"], bu_slug)
            self._register_ticket(key, t["id"], self.bu_meta[bu_slug]["client"], self.bu_meta[bu_slug]["id"], public=False, hidden=False)

        for key, bu_slug in [("acme_eng_dana", "acme-eng"), ("acme_ops_dana", "acme-ops")]:
            bu_id = self.bu_meta[bu_slug]["id"]
            st, _, body = http_req(f"{self.tix_base}/api/v2/tickets/portal", method="POST", headers=self.hdr_dana, data={"title": f"Dana in {bu_slug}", "businessUnitId": bu_id, "priority": "high"})
            self.assertEqual(st, 201)
            self._register_ticket(key, json.loads(body)["id"], self.c_acme, bu_id, public=False, hidden=False)

        # 5. Staff & Admin create public tickets (with PII, messageId, public & internal comments) across all 4 tenants
        for key, hdr, bu_slug, title, email, msgid in [
            ("acme_eng_pub", self.hdr_staff, "acme-eng", "Acme Public Status: API Latency", "vip-acme@acme.com", "msg-acme-pub@acme.com"),
            ("beta_sec_pub", self.hdr_admin, "beta-sec", "Beta Public Status: Key Rotation", "ciso@beta.io", "msg-beta-pub@beta.io"),
            ("sandbox_pub", self.hdr_staff, "sandbox", "Sandbox Public Notice: Demo Window", "demo@public.example", "msg-sandbox-pub@public.example"),
            ("delta_pub", self.hdr_admin, "delta-core", "Delta Public Status: Maintenance", "ops@delta.io", "msg-delta-pub@delta.io"),
        ]:
            bu_id = self.bu_meta[bu_slug]["id"]
            st, _, body = http_req(
                f"{self.tix_base}/api/v2/tickets",
                method="POST",
                headers=hdr,
                data={"title": title, "detail": f"Advisory {key}", "priority": "high", "public": True, "businessUnitId": bu_id, "requesterName": "Reporter", "requesterEmail": email, "externalMessageId": msgid},
            )
            self.assertEqual(st, 201)
            tid = json.loads(body)["id"]
            self._register_ticket(key, tid, self.bu_meta[bu_slug]["client"], bu_id, public=True, hidden=False)
            self.assertEqual(http_req(f"{self.tix_base}/api/v2/tickets/{tid}/comments", method="POST", headers=self.hdr_staff, data={"text": f"Public update on {key}", "public": True})[0], 201)
            self.assertEqual(http_req(f"{self.tix_base}/api/v2/tickets/{tid}/comments", method="POST", headers=self.hdr_staff, data={"text": f"INTERNAL-ONLY-NOTE-{key}", "public": False})[0], 201)

        # 6. Hidden=true + public=true ticket (must NEVER appear on /public)
        st, _, body = http_req(f"{self.tix_base}/api/v2/tickets", method="POST", headers=self.hdr_staff, data={"title": "Acme Hidden Public", "public": True, "businessUnitId": self.bu_acme_eng})
        self.assertEqual(st, 201)
        hidden_tid = json.loads(body)["id"]
        self.psql(f"UPDATE \"Ticket\" SET \"hidden\" = true WHERE \"id\" = '{hidden_tid}';")
        self._register_ticket("acme_hidden_pub", hidden_tid, self.c_acme, self.bu_acme_eng, public=True, hidden=True)

        # 7. Unassigned-BU ticket (businessUnitId = NULL): visible ONLY to staff/admin
        st, _, body = http_req(f"{self.tix_base}/api/v2/tickets", method="POST", headers=self.hdr_staff, data={"title": "Internal Provider Ops (No BU)", "priority": "low"})
        self.assertEqual(st, 201)
        self._register_ticket("unassigned_bu", json.loads(body)["id"], None, None, public=False, hidden=False)

    def _register_ticket(self, key: str, tid: str, client_id, bu_id, public: bool, hidden: bool):
        self.tickets[key] = tid
        self.ticket_meta[key] = {"id": tid, "client": client_id, "bu": bu_id, "public": public, "hidden": hidden}

    def test_03_staff_ticket_endpoint_denial_and_header_spoofing_matrix(self):
        """Negative RBAC matrix: all 10 staff/admin ticket endpoints (incl. by-message) x 5 denied roles = 50 cells + header spoofing."""
        tid = self.tickets["acme_eng_pub"]
        staff_ops = [
            ("GET", f"{self.tix_base}/api/v2/tickets", None),
            ("GET", f"{self.tix_base}/api/v2/tickets/metrics", None),
            ("GET", f"{self.tix_base}/api/v2/tickets/by-message/msg-acme-pub@acme.com", None),
            ("GET", f"{self.tix_base}/api/v2/tickets/{tid}", None),
            ("POST", f"{self.tix_base}/api/v2/tickets", {"title": "Denied create"}),
            ("PATCH", f"{self.tix_base}/api/v2/tickets/{tid}", {"priority": "low"}),
            ("PUT", f"{self.tix_base}/api/v2/tickets/{tid}/business-unit", {"businessUnitId": self.bu_acme_ops}),
            ("POST", f"{self.tix_base}/api/v2/tickets/{tid}/comments", {"text": "Denied", "public": False}),
            ("POST", f"{self.tix_base}/api/v2/tickets/{tid}/time-entries", {"minutes": 15, "title": "Denied"}),
            ("DELETE", f"{self.tix_base}/api/v2/tickets/{tid}", None),
        ]
        spoof = {"X-Spearmint-Client-Id": self.c_acme, "X-Spearmint-Business-Unit-Id": self.bu_acme_eng}
        denied_actors = [
            ("anon", {}, 401),
            ("alice", {**self.hdr_alice, **spoof}, 403),
            ("bob", {**self.hdr_bob, **spoof}, 403),
            ("dana", {**self.hdr_dana, **spoof}, 403),
            ("guest", {**self.hdr_guest, **spoof}, 403),
        ]
        for actor, hdrs, expected_st in denied_actors:
            for method, url, payload in staff_ops:
                self.record_cell("staff_ticket_rbac_negative")
                with self.subTest(actor=actor, method=method, path=url.split("/api/v2/")[1]):
                    st, _, body = http_req(url, method=method, headers=hdrs, data=payload)
                    self.assertEqual(st, expected_st, f"got {st}: {body}")

        # External user sending spoofed scoping headers to /portal cannot escape their own BU
        st, _, body = http_req(f"{self.tix_base}/api/v2/tickets/portal", headers={**self.hdr_bob, **spoof})
        self.assertEqual(st, 200)
        self.assertEqual({t["id"] for t in json.loads(body)["items"]}, {self.tickets["beta_sec_bob"], self.tickets["beta_sec_pub"]})

        # Staff allowed on by-message, detail (sees internal note), time-entries, but denied on DELETE (403); Admin DELETE -> 204
        self.assertEqual(http_req(f"{self.tix_base}/api/v2/tickets/by-message/msg-acme-pub@acme.com", headers=self.hdr_staff)[0], 200)
        st, _, body = http_req(f"{self.tix_base}/api/v2/tickets/{tid}", headers=self.hdr_staff)
        self.assertEqual(st, 200)
        self.assertIn("INTERNAL-ONLY-NOTE", body.decode())
        self.assertEqual(http_req(f"{self.tix_base}/api/v2/tickets/{tid}/time-entries", method="POST", headers=self.hdr_staff, data={"minutes": 10, "title": "Triage"})[0], 201)

        st, _, tmp = http_req(f"{self.tix_base}/api/v2/tickets", method="POST", headers=self.hdr_staff, data={"title": "Disposable", "businessUnitId": self.bu_sandbox})
        tmp_id = json.loads(tmp)["id"]
        self.assertEqual(http_req(f"{self.tix_base}/api/v2/tickets/{tmp_id}", method="DELETE", headers=self.hdr_staff)[0], 403)
        self.assertEqual(http_req(f"{self.tix_base}/api/v2/tickets/{tmp_id}", method="DELETE", headers=self.hdr_admin)[0], 204)

    def test_04_portal_read_and_comment_full_cartesian_matrices(self):
        """Full cartesian matrices: Portal Read (9 actors x 14 tickets = 126 cells) + Portal Comment (8 actors x 14 tickets = 112 cells)."""
        # 1. Portal Read cartesian matrix: 7 external users + staff + admin x all 14 tickets = 126 cells
        for uname, umeta in self.ext_users.items():
            for tkey, tmeta in self.ticket_meta.items():
                if tmeta["bu"] in umeta["bus"]:
                    expected = 200
                elif tmeta["client"] == umeta["client"] and tmeta["bu"] is not None:
                    expected = 403
                else:
                    expected = 404
                self.record_cell("portal_read_cartesian")
                with self.subTest(matrix="portal_read", user=uname, ticket=tkey, expected=expected):
                    st, _, body = http_req(f"{self.tix_base}/api/v2/tickets/portal/{tmeta['id']}", headers=umeta["hdr"])
                    self.assertEqual(st, expected, f"got {st}: {body}")
                    if st == 200:
                        self.assertNotIn("INTERNAL-ONLY-NOTE", body.decode())

        # Staff and Admin calling /portal/:id get 200 estate-wide (still stripping internal comments on Portal DTO!)
        for role, hdr in [("staff", self.hdr_staff), ("admin", self.hdr_admin)]:
            for tkey, tmeta in self.ticket_meta.items():
                self.record_cell("portal_read_cartesian")
                with self.subTest(matrix="portal_read_staff", role=role, ticket=tkey):
                    st, _, body = http_req(f"{self.tix_base}/api/v2/tickets/portal/{tmeta['id']}", headers=hdr)
                    self.assertEqual(st, 200, f"got {st}: {body}")
                    self.assertNotIn("INTERNAL-ONLY-NOTE", body.decode())

        # 2. Portal Comment cartesian matrix: (7 external users + anon) x all 14 tickets = 112 cells
        for tkey, tmeta in self.ticket_meta.items():
            self.record_cell("portal_comment_cartesian")
            with self.subTest(matrix="portal_comment", user="anon", ticket=tkey):
                self.assertEqual(http_req(f"{self.tix_base}/api/v2/tickets/portal/{tmeta['id']}/comments", method="POST", data={"text": "anon"})[0], 401)
            for uname, umeta in self.ext_users.items():
                if tmeta["bu"] in umeta["bus"]:
                    expected = 201
                elif tmeta["client"] == umeta["client"] and tmeta["bu"] is not None:
                    expected = 403
                else:
                    expected = 404
                self.record_cell("portal_comment_cartesian")
                with self.subTest(matrix="portal_comment", user=uname, ticket=tkey, expected=expected):
                    # Attempt to pass public=false; backend must force public=true for portal comments
                    st, _, body = http_req(
                        f"{self.tix_base}/api/v2/tickets/portal/{tmeta['id']}/comments",
                        method="POST",
                        headers=umeta["hdr"],
                        data={"text": f"Comment {uname}->{tkey}", "public": False},
                    )
                    self.assertEqual(st, expected, f"got {st}: {body}")

    def test_05_public_ticket_read_full_cartesian_matrix_and_toggle(self):
        """Full cartesian matrix: 9 Host/CNAME states x 14 tickets = 126 cells + live public toggle + cross-tenant Bearer."""
        for hname, hmeta in self.hosts.items():
            for tkey, tmeta in self.ticket_meta.items():
                expected = 200 if (hmeta["portal_ok"] and hmeta["client"] == tmeta["client"] and tmeta["public"] and not tmeta["hidden"]) else 404
                self.record_cell("public_ticket_cartesian")
                with self.subTest(host=hname, ticket=tkey, expected=expected):
                    st, _, body = http_req(f"{self.tix_base}/api/v2/tickets/public/{tmeta['id']}", headers=hmeta["hdr"])
                    self.assertEqual(st, expected, f"got {st}: {body}")
                    if st == 200:
                        text = body.decode()
                        self.assertNotIn("INTERNAL-ONLY-NOTE", text)
                        self.assertNotIn("requesterEmail", text)

        # Authenticated external user (Bob from Beta) hitting Acme /public still cannot see Acme private tickets
        self.assertEqual(http_req(f"{self.tix_base}/api/v2/tickets/public/{self.tickets['acme_eng_pub']}", headers={**self.hosts["acme-both"]["hdr"], **self.hdr_bob})[0], 200)
        self.assertEqual(http_req(f"{self.tix_base}/api/v2/tickets/public/{self.tickets['acme_eng_alice']}", headers={**self.hosts["acme-both"]["hdr"], **self.hdr_bob})[0], 404)

        # Live public toggle: private -> public -> private
        toggle_tid = self.tickets["acme_ops_carol"]
        self.assertEqual(http_req(f"{self.tix_base}/api/v2/tickets/public/{toggle_tid}", headers=self.hosts["acme-both"]["hdr"])[0], 404)
        self.assertEqual(http_req(f"{self.tix_base}/api/v2/tickets/{toggle_tid}", method="PATCH", headers=self.hdr_staff, data={"public": True})[0], 200)
        self.assertEqual(http_req(f"{self.tix_base}/api/v2/tickets/public/{toggle_tid}", headers=self.hosts["acme-both"]["hdr"])[0], 200)
        self.assertEqual(http_req(f"{self.tix_base}/api/v2/tickets/public/{toggle_tid}", headers=self.hosts["beta-both"]["hdr"])[0], 404)
        self.assertEqual(http_req(f"{self.tix_base}/api/v2/tickets/{toggle_tid}", method="PATCH", headers=self.hdr_staff, data={"public": False})[0], 200)
        self.assertEqual(http_req(f"{self.tix_base}/api/v2/tickets/public/{toggle_tid}", headers=self.hosts["acme-both"]["hdr"])[0], 404)

    def test_06_live_transfer_deactivation_and_revocation_truth_table(self):
        """Verify BU transfer (no requester-email bypass), BU deactivation, Tenant deactivation, and live membership revocation."""
        # 1. Transferring Alice's OWN created ticket (email=alice@acme.com) from acme-eng to acme-ops revokes Alice immediately
        alice_own_tid = self.tickets["acme_eng_alice"]
        self.assertEqual(http_req(f"{self.tix_base}/api/v2/tickets/{alice_own_tid}/business-unit", method="PUT", headers=self.hdr_staff, data={"businessUnitId": self.bu_acme_ops})[0], 200)
        self.assertEqual(http_req(f"{self.tix_base}/api/v2/tickets/portal/{alice_own_tid}", headers=self.hdr_alice)[0], 403)
        self.assertEqual(http_req(f"{self.tix_base}/api/v2/tickets/portal/{alice_own_tid}/comments", method="POST", headers=self.hdr_alice, data={"text": "blocked"})[0], 403)
        self.assertEqual(http_req(f"{self.tix_base}/api/v2/tickets/portal/{alice_own_tid}", headers=self.hdr_carol)[0], 200)
        self.assertEqual(http_req(f"{self.tix_base}/api/v2/tickets/portal/{alice_own_tid}", headers=self.hdr_dana)[0], 200)
        self.assertEqual(http_req(f"{self.tix_base}/api/v2/tickets/portal/{alice_own_tid}", headers=self.hdr_bob)[0], 404)
        self.assertEqual(http_req(f"{self.tix_base}/api/v2/tickets/{alice_own_tid}/business-unit", method="PUT", headers=self.hdr_staff, data={"businessUnitId": self.bu_acme_eng})[0], 200)
        self.assertEqual(http_req(f"{self.tix_base}/api/v2/tickets/portal/{alice_own_tid}", headers=self.hdr_alice)[0], 200)

        # 2. Deactivating BU beta-billing blocks Eve immediately; reactivating restores access
        self.assertEqual(http_req(f"{self.ten_base}/api/v2/tenancy/business-units/{self.bu_beta_billing}", method="PATCH", headers=self.hdr_admin, data={"active": False})[0], 200)
        self.assertEqual(json.loads(http_req(f"{self.tix_base}/api/v2/tickets/portal", headers=self.hdr_eve)[2])["items"], [])
        self.assertEqual(http_req(f"{self.tix_base}/api/v2/tickets/portal/{self.tickets['beta_bill_eve']}", headers=self.hdr_eve)[0], 404)
        self.assertEqual(http_req(f"{self.tix_base}/api/v2/tickets/portal", method="POST", headers=self.hdr_eve, data={"title": "blocked"})[0], 403)
        self.assertEqual(http_req(f"{self.ten_base}/api/v2/tenancy/business-units/{self.bu_beta_billing}", method="PATCH", headers=self.hdr_admin, data={"active": True})[0], 200)
        self.assertEqual(http_req(f"{self.tix_base}/api/v2/tickets/portal/{self.tickets['beta_bill_eve']}", headers=self.hdr_eve)[0], 200)

        # 3. Live membership revocation removes Eve's access immediately
        self.assertEqual(http_req(f"{self.ten_base}/api/v2/tenancy/business-units/{self.bu_beta_billing}/members/{self.u_eve}", method="DELETE", headers=self.hdr_admin)[0], 204)
        self.assertEqual(http_req(f"{self.tix_base}/api/v2/tickets/portal/{self.tickets['beta_bill_eve']}", headers=self.hdr_eve)[0], 404)

        # 4. Deactivating Tenant 4 (Delta Co) blocks Frank's portal + Delta's public CNAME while Admin retains estate-wide access
        self.assertEqual(http_req(f"{self.ten_base}/api/v2/tenancy/clients/{self.c_delta}", method="PATCH", headers=self.hdr_admin, data={"active": False})[0], 200)
        self.hosts["delta-both"]["portal_ok"] = False
        self.hosts["delta-both"]["kb_ok"] = False
        self.assertEqual(http_req(f"{self.tix_base}/api/v2/tickets/portal/{self.tickets['delta_frank']}", headers=self.hdr_frank)[0], 404)
        self.assertEqual(http_req(f"{self.tix_base}/api/v2/tickets/portal", method="POST", headers=self.hdr_frank, data={"title": "blocked"})[0], 403)
        self.assertEqual(http_req(f"{self.tix_base}/api/v2/tickets/public", headers=self.hosts["delta-both"]["hdr"])[0], 404)
        self.assertEqual(http_req(f"{self.tix_base}/api/v2/tickets/{self.tickets['delta_frank']}", headers=self.hdr_admin)[0], 200)

    def test_07_kb_rbac_slugs_and_public_cartesian_matrix(self):
        """KB RBAC negative matrix (36 cells), per-tenant POST/PATCH slugs, Public KB cartesian (9 hosts x 5 slugs = 45 cells), live publish, notebooks."""
        # 1. Create external & internal articles across all 4 tenants (shared slug 'onboarding-guide' per tenant)
        specs = [
            ("acme_ext", self.hdr_staff, self.c_acme, "Acme Onboarding", "onboarding-guide", "Acme external docs", True),
            ("acme_int", self.hdr_staff, self.c_acme, "Acme Internal", "internal-escalation", "Acme INTERNAL runbook", False),
            ("beta_ext", self.hdr_admin, self.c_beta, "Beta Onboarding", "onboarding-guide", "Beta external docs", True),
            ("beta_int", self.hdr_staff, self.c_beta, "Beta Internal", "internal-keys", "Beta INTERNAL keys", False),
            ("sandbox_ext", self.hdr_staff, self.c_sandbox, "Sandbox Onboarding", "onboarding-guide", "Sandbox external docs", True),
            ("sandbox_int", self.hdr_admin, self.c_sandbox, "Sandbox Internal", "internal-mod", "Sandbox INTERNAL mod", False),
            ("delta_ext", self.hdr_admin, self.c_delta, "Delta Onboarding", "onboarding-guide", "Delta external docs", True),
        ]
        for key, hdr, cid, title, slug, content, published in specs:
            st, _, body = http_req(f"{self.kb_base}/api/v2/knowledge/articles", method="POST", headers=hdr, data={"clientId": cid, "title": title, "slug": slug, "body": content, "published": published})
            self.assertEqual(st, 201, f"Create KB {key} failed: {st} {body}")
            self.articles[key] = json.loads(body)["id"]

        # 2. KB RBAC negative matrix: 6 endpoints x 6 denied roles = 36 cells
        aid = self.articles["acme_ext"]
        kb_ops = [
            ("GET", f"{self.kb_base}/api/v2/knowledge/articles", None),
            ("POST", f"{self.kb_base}/api/v2/knowledge/articles", {"clientId": self.c_acme, "title": "Denied", "body": "x"}),
            ("PATCH", f"{self.kb_base}/api/v2/knowledge/articles/{aid}", {"title": "Hijacked"}),
            ("DELETE", f"{self.kb_base}/api/v2/knowledge/articles/{aid}", None),
            ("GET", f"{self.kb_base}/api/v2/knowledge/notebooks", None),
            ("POST", f"{self.kb_base}/api/v2/knowledge/notebooks", {"title": "Denied", "note": "x"}),
        ]
        for actor, hdr, expected in [
            ("anon", {}, 401),
            ("alice", self.hdr_alice, 403),
            ("carol", self.hdr_carol, 403),
            ("dana", self.hdr_dana, 403),
            ("bob", self.hdr_bob, 403),
            ("guest", self.hdr_guest, 403),
        ]:
            for method, url, payload in kb_ops:
                self.record_cell("kb_rbac_negative")
                with self.subTest(actor=actor, method=method, path=url.split("/api/v2/")[1]):
                    self.assertEqual(http_req(url, method=method, headers=hdr, data=payload)[0], expected)

        # 3. Tenant-scoped slug uniqueness on POST & PATCH
        self.assertEqual(http_req(f"{self.kb_base}/api/v2/knowledge/articles", method="POST", headers=self.hdr_staff, data={"clientId": self.c_acme, "title": "Dup", "slug": "onboarding-guide", "body": "dup"})[0], 409)
        self.assertEqual(http_req(f"{self.kb_base}/api/v2/knowledge/articles/{self.articles['beta_int']}", method="PATCH", headers=self.hdr_staff, data={"slug": "internal-escalation"})[0], 200)
        self.assertEqual(http_req(f"{self.kb_base}/api/v2/knowledge/articles/{self.articles['beta_int']}", method="PATCH", headers=self.hdr_staff, data={"slug": "internal-keys"})[0], 200)
        self.assertEqual(http_req(f"{self.kb_base}/api/v2/knowledge/articles/{self.articles['acme_int']}", method="PATCH", headers=self.hdr_staff, data={"slug": "onboarding-guide"})[0], 409)

        # 4. Full cartesian Public KB matrix: 9 Host/CNAME states x 5 slugs = 45 cells
        slugs = ["onboarding-guide", "internal-escalation", "internal-keys", "internal-mod", "does-not-exist"]
        expected_bodies = {self.c_acme: "Acme external docs", self.c_beta: "Beta external docs", self.c_sandbox: "Sandbox external docs"}
        for hname, hmeta in self.hosts.items():
            for slug in slugs:
                expected = 200 if (hmeta["kb_ok"] and slug == "onboarding-guide") else 404
                self.record_cell("public_kb_cartesian")
                with self.subTest(host=hname, slug=slug, expected=expected):
                    st, _, body = http_req(f"{self.kb_base}/api/v2/knowledge/public/articles/{slug}", headers=hmeta["hdr"])
                    self.assertEqual(st, expected, f"got {st}: {body}")
                    if st == 200:
                        art = json.loads(body)
                        self.assertEqual(art["clientId"], hmeta["client"])
                        self.assertEqual(art["body"], expected_bodies[hmeta["client"]])
                        self.assertTrue(art["published"])

        # 5. Live publish & unpublish transition + Admin-only delete + Notebook isolation
        self.assertEqual(http_req(f"{self.kb_base}/api/v2/knowledge/articles/{self.articles['acme_int']}", method="PATCH", headers=self.hdr_staff, data={"published": True})[0], 200)
        self.assertEqual(http_req(f"{self.kb_base}/api/v2/knowledge/public/articles/internal-escalation", headers=self.hosts["acme-both"]["hdr"])[0], 200)
        self.assertEqual(http_req(f"{self.kb_base}/api/v2/knowledge/public/articles/internal-escalation", headers=self.hosts["beta-both"]["hdr"])[0], 404)
        self.assertEqual(http_req(f"{self.kb_base}/api/v2/knowledge/articles/{self.articles['acme_int']}", method="PATCH", headers=self.hdr_staff, data={"published": False})[0], 200)
        self.assertEqual(http_req(f"{self.kb_base}/api/v2/knowledge/public/articles/internal-escalation", headers=self.hosts["acme-both"]["hdr"])[0], 404)

        st, _, tmp = http_req(f"{self.kb_base}/api/v2/knowledge/articles", method="POST", headers=self.hdr_staff, data={"clientId": self.c_sandbox, "title": "Temp", "body": "x", "published": False})
        tmp_aid = json.loads(tmp)["id"]
        self.assertEqual(http_req(f"{self.kb_base}/api/v2/knowledge/articles/{tmp_aid}", method="DELETE", headers=self.hdr_staff)[0], 403)
        self.assertEqual(http_req(f"{self.kb_base}/api/v2/knowledge/articles/{tmp_aid}", method="DELETE", headers=self.hdr_admin)[0], 204)

        st, _, anb = http_req(f"{self.kb_base}/api/v2/knowledge/notebooks", method="POST", headers=self.hdr_admin, data={"title": "Admin Private", "note": "admin-only"})
        st2, _, snb = http_req(f"{self.kb_base}/api/v2/knowledge/notebooks", method="POST", headers=self.hdr_staff, data={"title": "Staff Private", "note": "staff-only"})
        self.assertEqual((st, st2), (201, 201))
        self.assertEqual({n["id"] for n in json.loads(http_req(f"{self.kb_base}/api/v2/knowledge/notebooks", headers=self.hdr_admin)[2])["items"]}, {json.loads(anb)["id"]})
        self.assertEqual({n["id"] for n in json.loads(http_req(f"{self.kb_base}/api/v2/knowledge/notebooks", headers=self.hdr_staff)[2])["items"]}, {json.loads(snb)["id"]})

    def test_08_admin_and_staff_estate_wide_views_and_context(self):
        """Admin and Staff estate-wide views, tenant/BU scoping headers & aliases, metrics scoping, and viewContext."""
        for role_label, hdr in [("admin", self.hdr_admin), ("staff", self.hdr_staff)]:
            st, hdrs, body = http_req(f"{self.tix_base}/api/v2/tickets", headers=hdr)
            self.assertEqual(st, 200)
            data = json.loads(body)
            self.assertEqual(data["viewContext"]["scope"], "estate")
            self.assertEqual(data["viewContext"]["label"], "Estate-wide (All Tenants & BUs)")
            self.assertEqual(hdrs.get("x-spearmint-view-scope"), "estate")
            self.assertEqual({i["id"] for i in data["items"]}, set(self.tickets.values()))

            st, hdrs, body = http_req(f"{self.kb_base}/api/v2/knowledge/articles", headers=hdr)
            self.assertEqual(st, 200)
            kb_data = json.loads(body)
            self.assertEqual(kb_data["viewContext"]["scope"], "estate")
            self.assertEqual(kb_data["viewContext"]["label"], "Estate-wide (All Tenants)")
            self.assertEqual(hdrs.get("x-spearmint-view-scope"), "estate")
            self.assertEqual({a["id"] for a in kb_data["items"]}, set(self.articles.values()))

        # Tenant scoping (both header aliases) + metrics
        for hdr_name in ("X-Spearmint-Client-Id", "X-Tenant-Id"):
            st, hdrs, body = http_req(f"{self.tix_base}/api/v2/tickets", headers={**self.hdr_admin, hdr_name: self.c_acme})
            self.assertEqual(st, 200)
            v = json.loads(body)
            self.assertEqual(v["viewContext"]["scope"], "tenant")
            self.assertEqual(v["viewContext"]["label"], "Tenant: Acme Corp")
            self.assertEqual(hdrs.get("x-spearmint-view-context"), "Tenant: Acme Corp")
            self.assertEqual(len(v["items"]), 6)

        st, mhdrs, mbody = http_req(f"{self.tix_base}/api/v2/tickets/metrics", headers={**self.hdr_admin, "X-Spearmint-Client-Id": self.c_acme})
        self.assertEqual(st, 200)
        self.assertEqual(json.loads(mbody)["open"], 6)
        self.assertEqual(mhdrs.get("x-spearmint-view-context"), "Tenant: Acme Corp")

        # BU scoping (both header aliases)
        for hdr_name in ("X-Spearmint-Business-Unit-Id", "X-Business-Unit-Id"):
            st, hdrs, body = http_req(f"{self.tix_base}/api/v2/tickets", headers={**self.hdr_admin, hdr_name: self.bu_acme_eng})
            self.assertEqual(st, 200)
            v = json.loads(body)
            self.assertEqual(v["viewContext"]["scope"], "business_unit")
            self.assertEqual(v["viewContext"]["label"], "Acme Corp / Engineering (acme-eng)")
            self.assertEqual(hdrs.get("x-spearmint-view-context"), "Acme Corp / Engineering (acme-eng)")
            self.assertEqual(len(v["items"]), 4)

        # KB tenant scoping
        st, hdrs, body = http_req(f"{self.kb_base}/api/v2/knowledge/articles", headers={**self.hdr_admin, "X-Tenant-Id": self.c_beta})
        self.assertEqual(st, 200)
        kb_beta = json.loads(body)
        self.assertEqual(kb_beta["viewContext"]["label"], "Tenant: Beta LLC")
        self.assertEqual({a["id"] for a in kb_beta["items"]}, {self.articles["beta_ext"], self.articles["beta_int"]})

        # Portal & Public viewContext
        self.assertEqual(json.loads(http_req(f"{self.tix_base}/api/v2/tickets/portal", headers=self.hdr_alice)[2])["viewContext"]["label"], "Acme Corp / Engineering (acme-eng)")
        self.assertEqual(json.loads(http_req(f"{self.tix_base}/api/v2/tickets/public", headers=self.hosts["acme-both"]["hdr"])[2])["viewContext"]["label"], "Public: Acme Corp")
        self.assertEqual(json.loads(http_req(f"{self.kb_base}/api/v2/knowledge/public/articles", headers=self.hosts["beta-both"]["hdr"])[2])["viewContext"]["label"], "Public KB: Beta LLC")

    def test_09_negative_input_validation_and_unknown_resource_matrix(self):
        """Negative validation matrix: malformed/missing fields (400), unknown IDs/contexts (404), method not allowed (405), and conflicts (409)."""
        tid = self.tickets["acme_eng_alice"]
        aid = self.articles["acme_ext"]
        cases = [
            # Tickets validation & unknown resources (canonical 400 vs 404 vs 405)
            ("ticket_missing_title_staff", "POST", f"{self.tix_base}/api/v2/tickets", self.hdr_staff, {"title": "   "}, 400),
            ("ticket_invalid_priority_staff", "POST", f"{self.tix_base}/api/v2/tickets", self.hdr_staff, {"title": "Bad prio", "priority": "urgent"}, 400),
            ("ticket_unknown_bu_staff", "POST", f"{self.tix_base}/api/v2/tickets", self.hdr_staff, {"title": "Bad BU", "businessUnitId": "no-such-bu"}, 404),
            ("ticket_missing_title_portal", "POST", f"{self.tix_base}/api/v2/tickets/portal", self.hdr_alice, {"title": ""}, 400),
            ("ticket_patch_empty_title", "PATCH", f"{self.tix_base}/api/v2/tickets/{tid}", self.hdr_staff, {"title": "   "}, 400),
            ("ticket_patch_invalid_priority", "PATCH", f"{self.tix_base}/api/v2/tickets/{tid}", self.hdr_staff, {"priority": "urgent"}, 400),
            ("ticket_empty_portal_comment", "POST", f"{self.tix_base}/api/v2/tickets/portal/{tid}/comments", self.hdr_alice, {"text": "   "}, 400),
            ("ticket_empty_staff_comment", "POST", f"{self.tix_base}/api/v2/tickets/{tid}/comments", self.hdr_staff, {"text": ""}, 400),
            ("ticket_unknown_staff_comment", "POST", f"{self.tix_base}/api/v2/tickets/no-such-ticket/comments", self.hdr_staff, {"text": "valid"}, 404),
            ("ticket_zero_minutes", "POST", f"{self.tix_base}/api/v2/tickets/{tid}/time-entries", self.hdr_staff, {"minutes": 0}, 400),
            ("ticket_negative_minutes", "POST", f"{self.tix_base}/api/v2/tickets/{tid}/time-entries", self.hdr_staff, {"minutes": -10}, 400),
            ("ticket_unknown_time_entry", "POST", f"{self.tix_base}/api/v2/tickets/no-such-ticket/time-entries", self.hdr_staff, {"minutes": 15}, 404),
            ("ticket_unknown_get", "GET", f"{self.tix_base}/api/v2/tickets/no-such-ticket", self.hdr_admin, None, 404),
            ("ticket_unknown_patch", "PATCH", f"{self.tix_base}/api/v2/tickets/no-such-ticket", self.hdr_admin, {"title": "x"}, 404),
            ("ticket_unknown_delete", "DELETE", f"{self.tix_base}/api/v2/tickets/no-such-ticket", self.hdr_admin, None, 404),
            ("ticket_unknown_transfer_bu", "PUT", f"{self.tix_base}/api/v2/tickets/{tid}/business-unit", self.hdr_admin, {"businessUnitId": "no-such-bu"}, 404),
            ("ticket_unknown_message_id", "GET", f"{self.tix_base}/api/v2/tickets/by-message/no-such-msg", self.hdr_admin, None, 404),
            ("ticket_mismatched_scope_hdr", "GET", f"{self.tix_base}/api/v2/tickets", {**self.hdr_admin, "X-Spearmint-Client-Id": self.c_beta, "X-Spearmint-Business-Unit-Id": self.bu_acme_eng}, None, 404),
            ("ticket_unknown_scope_hdr", "GET", f"{self.tix_base}/api/v2/tickets", {**self.hdr_admin, "X-Spearmint-Client-Id": "no-such-client"}, None, 404),
            # Knowledge validation & unknown resources (canonical 400 vs 404)
            ("kb_missing_client", "POST", f"{self.kb_base}/api/v2/knowledge/articles", self.hdr_staff, {"title": "No tenant", "body": "x"}, 400),
            ("kb_unknown_client", "POST", f"{self.kb_base}/api/v2/knowledge/articles", self.hdr_staff, {"clientId": "no-such-client", "title": "Bad tenant", "body": "x"}, 404),
            ("kb_missing_title", "POST", f"{self.kb_base}/api/v2/knowledge/articles", self.hdr_staff, {"clientId": self.c_acme, "title": " ", "body": "x"}, 400),
            ("kb_missing_body", "POST", f"{self.kb_base}/api/v2/knowledge/articles", self.hdr_staff, {"clientId": self.c_acme, "title": "No body"}, 400),
            ("kb_patch_empty_title", "PATCH", f"{self.kb_base}/api/v2/knowledge/articles/{aid}", self.hdr_staff, {"title": "  "}, 400),
            ("kb_patch_empty_slug", "PATCH", f"{self.kb_base}/api/v2/knowledge/articles/{aid}", self.hdr_staff, {"slug": ""}, 400),
            ("kb_unknown_patch", "PATCH", f"{self.kb_base}/api/v2/knowledge/articles/no-such-article", self.hdr_staff, {"published": True}, 404),
            ("kb_unknown_delete", "DELETE", f"{self.kb_base}/api/v2/knowledge/articles/no-such-article", self.hdr_admin, None, 404),
            ("kb_unknown_scope_hdr", "GET", f"{self.kb_base}/api/v2/knowledge/articles", {**self.hdr_admin, "X-Spearmint-Client-Id": "no-such-client"}, None, 404),
            ("nb_missing_title", "POST", f"{self.kb_base}/api/v2/knowledge/notebooks", self.hdr_staff, {"title": "", "note": "x"}, 400),
            ("nb_missing_note", "POST", f"{self.kb_base}/api/v2/knowledge/notebooks", self.hdr_staff, {"title": "No note"}, 400),
        ]
        for label, method, url, hdrs, payload, expected in cases:
            self.record_cell("input_validation_negative")
            with self.subTest(case=label):
                st, rh, body = http_req(url, method=method, headers=hdrs, data=payload)
                self.assertEqual(st, expected, f"got {st}: {body}")
                self.assertIn("application/problem+json", rh.get("content-type", ""))

    def test_10_direct_httponly_cookie_auth_without_bff_proxy(self):
        """Zero-pod CDN mode: services authenticate directly via Cookie: session=<jwt> without an Nginx BFF."""
        alice_tok = self.oidc_token("alice@acme.com")
        admin_tok = self.oidc_token("admin@barefootcoders.com")
        cookie_cases = [
            # Positive: direct session cookie (single cookie and surrounded by other cookies)
            ("alice_portal_single_cookie", f"{self.tix_base}/api/v2/tickets/portal", {"Cookie": f"session={alice_tok}"}, 200),
            ("alice_portal_multi_cookie", f"{self.tix_base}/api/v2/tickets/portal", {"Cookie": f"theme=dark; session={alice_tok}; tz=UTC"}, 200),
            ("admin_estate_tickets_cookie", f"{self.tix_base}/api/v2/tickets", {"Cookie": f"session={admin_tok}"}, 200),
            ("admin_estate_kb_cookie", f"{self.kb_base}/api/v2/knowledge/articles", {"Cookie": f"foo=bar; session={admin_tok}"}, 200),
            ("admin_tenancy_cookie", f"{self.ten_base}/api/v2/tenancy/clients", {"Cookie": f"session={admin_tok}"}, 200),
            # Negative: cookie name spoofing, empty session, malformed, rogue-signed, expired, wrong-aud, external RBAC
            ("cookie_name_prefix_spoof", f"{self.tix_base}/api/v2/tickets/portal", {"Cookie": f"mysession={alice_tok}"}, 401),
            ("cookie_empty_after_logout", f"{self.tix_base}/api/v2/tickets/portal", {"Cookie": "session=; theme=dark"}, 401),
            ("cookie_malformed_jwt", f"{self.tix_base}/api/v2/tickets/portal", {"Cookie": "session=not-a-jwt"}, 401),
            ("cookie_rogue_sig", f"{self.tix_base}/api/v2/tickets/portal", self.session_cookie("alice@acme.com", pem=self.rogue_pem), 401),
            ("cookie_expired", f"{self.tix_base}/api/v2/tickets/portal", self.session_cookie("alice@acme.com", exp_offset=-120), 401),
            ("cookie_wrong_aud", f"{self.tix_base}/api/v2/tickets/portal", self.session_cookie("alice@acme.com", aud="wrong-aud"), 401),
            ("cookie_external_denied_staff", f"{self.tix_base}/api/v2/tickets", {"Cookie": f"session={alice_tok}"}, 403),
            ("cookie_external_denied_kb", f"{self.kb_base}/api/v2/knowledge/articles", {"Cookie": f"session={alice_tok}"}, 403),
        ]
        for label, url, hdrs, expected in cookie_cases:
            self.record_cell("direct_cookie_auth")
            with self.subTest(case=label):
                st, _, body = http_req(url, headers=hdrs)
                self.assertEqual(st, expected, f"got {st}: {body}")


if __name__ == "__main__":
    unittest.main(verbosity=2)

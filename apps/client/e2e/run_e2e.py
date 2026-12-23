#!/usr/bin/env python3
"""Containerized Playwright E2E runner for Spearmint Client.

Spins up Postgres 17 + Prisma migrations + all 7 v2 microservices + a mock OIDC IdP
+ spearmint-client on an isolated Podman network, then executes the portable
Playwright container (`localhost/spearmint-playwright:0.1.0`) against the live stack.

Usage:
  python3 apps/client/e2e/run_e2e.py
"""

import base64
import http.server
import json
import os
import shutil
import socket
import subprocess
import sys
import tempfile
import threading
import time
import urllib.error
import urllib.parse
import urllib.request

CLIENT_IMAGE = os.environ.get("CLIENT_IMAGE", "localhost/spearmint-client:0.6.3")
PLAYWRIGHT_IMAGE = os.environ.get("PLAYWRIGHT_IMAGE", "localhost/spearmint-playwright:0.1.0")
IDENTITY_IMAGE = os.environ.get("IDENTITY_IMAGE", "localhost/spearmint-identity:0.1.6")
TENANCY_IMAGE = os.environ.get("TENANCY_IMAGE", "localhost/spearmint-tenancy:0.1.11")
STORAGE_IMAGE = os.environ.get("STORAGE_IMAGE", "localhost/spearmint-storage:0.1.7")
TICKETS_IMAGE = os.environ.get("TICKETS_IMAGE", "localhost/spearmint-tickets:0.1.10")
KNOWLEDGE_IMAGE = os.environ.get("KNOWLEDGE_IMAGE", "localhost/spearmint-knowledge:0.1.9")
INTEGRATIONS_IMAGE = os.environ.get("INTEGRATIONS_IMAGE", "localhost/spearmint-integrations:0.1.7")
ADMIN_IMAGE = os.environ.get("ADMIN_IMAGE", "localhost/spearmint-admin:0.1.4")
MIGRATE_IMAGE = os.environ.get("MIGRATE_IMAGE", "localhost/spearmint-migrate:0.3.4")
PG_IMAGE = os.environ.get("PG_IMAGE", "docker.io/library/postgres:17-alpine")
IAP_AUD = "/projects/12345/global/backendServices/spearmint"
OIDC_CLIENT_ID = "spearmint-portal"
IAP_KID = "pw-e2e-iap-1"
OIDC_KID = "pw-e2e-oidc-1"


def b64u(data: bytes) -> str:
    return base64.urlsafe_b64encode(data).rstrip(b"=").decode("ascii")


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


def der_sig_to_raw_p256(der: bytes) -> bytes:
    idx = 2
    r_len = der[idx + 1]
    r = der[idx + 2 : idx + 2 + r_len]
    idx = idx + 2 + r_len
    s_len = der[idx + 1]
    s = der[idx + 2 : idx + 2 + s_len]
    return r[-32:].rjust(32, b"\x00") + s[-32:].rjust(32, b"\x00")


def sign_es256(pem_path: str, kid: str, claims: dict) -> str:
    hdr = b64u(json.dumps({"alg": "ES256", "typ": "JWT", "kid": kid}, separators=(",", ":")).encode())
    payload = b64u(json.dumps(claims, separators=(",", ":")).encode())
    proc = subprocess.run(
        ["openssl", "dgst", "-sha256", "-sign", pem_path],
        input=f"{hdr}.{payload}".encode("ascii"),
        stdout=subprocess.PIPE,
        stderr=subprocess.PIPE,
        check=True,
    )
    return f"{hdr}.{payload}.{b64u(der_sig_to_raw_p256(proc.stdout))}"


def start_mock_idp(iap_jwk: dict, oidc_jwk: dict, oidc_pem: str, host_alias: str):
    class Handler(http.server.BaseHTTPRequestHandler):
        def do_GET(self):
            base = f"http://{host_alias}:{self.server.server_address[1]}"
            parsed = urllib.parse.urlparse(self.path)
            if parsed.path == "/iap/jwks.json":
                body = json.dumps({"keys": [iap_jwk]}).encode()
            elif parsed.path == "/oidc/.well-known/openid-configuration":
                body = json.dumps(
                    {
                        "issuer": f"{base}/oidc",
                        "jwks_uri": f"{base}/oidc/jwks.json",
                        "token_endpoint": f"{base}/oidc/token",
                        "authorization_endpoint": f"http://127.0.0.1:{self.server.server_address[1]}/oidc/authorize",
                    }
                ).encode()
            elif parsed.path == "/oidc/jwks.json":
                body = json.dumps({"keys": [oidc_jwk]}).encode()
            elif parsed.path == "/oidc/authorize":
                qs = urllib.parse.parse_qs(parsed.query)
                redirect_uri = qs.get("redirect_uri", [""])[0]
                state = qs.get("state", ["local"])[0]
                sep = "&" if "?" in redirect_uri else "?"
                loc = f"{redirect_uri}{sep}code=alice-code&state={urllib.parse.quote(state)}"
                self.send_response(302)
                self.send_header("Location", loc)
                self.end_headers()
                return
            else:
                self.send_response(404)
                self.end_headers()
                return
            self.send_response(200)
            self.send_header("Content-Type", "application/json")
            self.send_header("Content-Length", str(len(body)))
            self.end_headers()
            self.wfile.write(body)

        def do_POST(self):
            base = f"http://{host_alias}:{self.server.server_address[1]}"
            length = int(self.headers.get("Content-Length", "0"))
            raw = self.rfile.read(length).decode("utf-8", errors="replace")
            if self.path == "/oidc/token":
                params = urllib.parse.parse_qs(raw)
                code = params.get("code", [""])[0]
                if code != "alice-code":
                    self.send_response(400)
                    self.end_headers()
                    return
                now = int(time.time())
                id_tok = sign_es256(
                    oidc_pem,
                    OIDC_KID,
                    {
                        "iss": f"{base}/oidc",
                        "aud": OIDC_CLIENT_ID,
                        "sub": "alice-sub-1",
                        "email": "alice@acme.example",
                        "name": "Alice Acme",
                        "groups": ["bu:acme-eng"],
                        "iat": now,
                        "exp": now + 3600,
                    },
                )
                body = json.dumps(
                    {"id_token": id_tok, "access_token": id_tok, "token_type": "Bearer"}
                ).encode()
                self.send_response(200)
                self.send_header("Content-Type", "application/json")
                self.send_header("Content-Length", str(len(body)))
                self.end_headers()
                self.wfile.write(body)
                return
            self.send_response(404)
            self.end_headers()

        def log_message(self, fmt, *args):
            pass

    srv = http.server.ThreadingHTTPServer(("0.0.0.0", 0), Handler)
    threading.Thread(target=srv.serve_forever, daemon=True).start()
    return srv, srv.server_address[1]


def free_port() -> int:
    with socket.socket() as s:
        s.bind(("127.0.0.1", 0))
        return s.getsockname()[1]


def http_req(url: str, method="GET", headers=None, data=None):
    r = urllib.request.Request(url, method=method, headers=headers or {}, data=data)
    try:
        with urllib.request.urlopen(r, timeout=15) as resp:
            return resp.status, {k.lower(): v for k, v in resp.headers.items()}, resp.read()
    except urllib.error.HTTPError as e:
        with e:
            return e.code, {k.lower(): v for k, v in e.headers.items()}, e.read()


def wait_http_200(url: str, timeout: float = 30.0):
    deadline = time.time() + timeout
    last_err = None
    while time.time() < deadline:
        try:
            st, _, body = http_req(url)
            if st == 200:
                return
            last_err = f"status={st} body={body.decode('utf-8', errors='replace')[:200]}"
        except Exception as e:
            last_err = str(e)
        time.sleep(0.25)
    raise RuntimeError(f"Timed out waiting for 200 from {url}: {last_err}")


def json_req(url: str, method="GET", token: str = None, payload=None):
    hdrs = {"Content-Type": "application/json"}
    if token:
        hdrs["Authorization"] = f"Bearer {token}"
    data = json.dumps(payload).encode() if payload is not None else None
    st, _, body = http_req(url, method=method, headers=hdrs, data=data)
    return st, json.loads(body.decode()) if body else None


def main() -> int:
    tmpdir = tempfile.mkdtemp(prefix="spearmint-pw-e2e-")
    net_name = f"spearmint-pw-{os.getpid()}"
    containers: list[str] = []
    idp_srv = None

    try:
        iap_pem, iap_jwk = generate_es256_key(tmpdir, "iap", IAP_KID)
        oidc_pem, oidc_jwk = generate_es256_key(tmpdir, "oidc", OIDC_KID)
        idp_srv, idp_port = start_mock_idp(iap_jwk, oidc_jwk, oidc_pem, "host.containers.internal")

        subprocess.run(["podman", "network", "create", net_name], check=True, stdout=subprocess.DEVNULL)

        # 1. Postgres 17
        pg_name = f"{net_name}-pg"
        pg_cid = subprocess.check_output(
            [
                "podman", "run", "-d", "--rm",
                "--network", net_name,
                "--name", pg_name,
                "-e", "POSTGRES_USER=postgres",
                "-e", "POSTGRES_PASSWORD=postgres",
                "-e", "POSTGRES_DB=spearmint",
                PG_IMAGE,
            ],
            text=True,
        ).strip()
        containers.append(pg_cid)

        for _ in range(60):
            rc = subprocess.run(
                ["podman", "exec", pg_name, "pg_isready", "-U", "postgres", "-d", "spearmint"],
                stdout=subprocess.DEVNULL,
                stderr=subprocess.DEVNULL,
            ).returncode
            if rc == 0:
                break
            time.sleep(0.5)

        db_url = f"postgresql://postgres:postgres@{pg_name}:5432/spearmint?schema=public"

        # 2. Prisma migrations
        subprocess.run(
            ["podman", "run", "--rm", "--network", net_name, "-e", f"DATABASE_URL={db_url}", MIGRATE_IMAGE],
            check=True,
            stdout=subprocess.DEVNULL,
        )

        # Seed admin user
        subprocess.run(
            [
                "podman", "exec", "-i", pg_name, "psql", "-U", "postgres", "-d", "spearmint", "-c",
                """INSERT INTO "User" ("id","name","email","password","isAdmin","external_user","createdAt","updatedAt")
                   VALUES ('pw-admin-1','Admin User','admin@barefootcoders.com','!sso-only',true,false,NOW(),NOW())
                   ON CONFLICT ("email") DO NOTHING;""",
            ],
            check=True,
            stdout=subprocess.DEVNULL,
        )

        client_port = free_port()
        client_url = f"http://127.0.0.1:{client_port}"
        idp_base = f"http://host.containers.internal:{idp_port}"
        common_env = [
            "--network", net_name,
            "--add-host", "host.containers.internal:host-gateway",
            "-e", f"DATABASE_URL={db_url}",
            "-e", f"IAP_JWKS_URL={idp_base}/iap/jwks.json",
            "-e", f"IAP_AUDIENCE={IAP_AUD}",
            "-e", f"OIDC_ISSUER={idp_base}/oidc",
            "-e", f"OIDC_AUDIENCE={OIDC_CLIENT_ID}",
            "-e", "OIDC_ENABLED=true",
            "-e", f"OIDC_TOKEN_URL={idp_base}/oidc/token",
            "-e", f"OIDC_AUTHORIZATION_URL=http://127.0.0.1:{idp_port}/oidc/authorize",
            "-e", f"OIDC_REDIRECT_URI={client_url}/auth/oidc",
            "-e", "JOSE_ALLOW_INSECURE_HTTP=1",
            "-e", "LLM_FETCH_ALLOW_PRIVATE_NET=1",
        ]

        # 3. Start all 7 v2 microservices
        st_dir = tempfile.mkdtemp(prefix="spearmint-store-", dir=tmpdir)
        os.chmod(st_dir, 0o700)
        services = [
            (f"{net_name}-identity", ["-e", "IDENTITY_PORT=3004"], IDENTITY_IMAGE),
            (f"{net_name}-tenancy", ["-e", "TENANCY_PORT=3002"], TENANCY_IMAGE),
            (f"{net_name}-knowledge", ["-e", "KNOWLEDGE_PORT=3006"], KNOWLEDGE_IMAGE),
            (f"{net_name}-integrations", ["-e", "INTEGRATIONS_PORT=3007"], INTEGRATIONS_IMAGE),
            (
                f"{net_name}-storage",
                [
                    "--userns=keep-id:uid=65532,gid=65534",
                    "-v", f"{st_dir}:/var/lib/spearmint-store:rw,Z",
                    "-e", "STORAGE_PORT=3003",
                    "-e", "STORAGE_URL=file:///var/lib/spearmint-store",
                ],
                STORAGE_IMAGE,
            ),
            (f"{net_name}-tickets", ["-e", "TICKETS_PORT=3005"], TICKETS_IMAGE),
            (f"{net_name}-admin", ["-e", "ADMIN_PORT=3008"], ADMIN_IMAGE),
        ]
        for name, extra, img in services:
            cid = subprocess.check_output(
                ["podman", "run", "-d", "--rm", "--name", name, *common_env, *extra, img],
                text=True,
            ).strip()
            containers.append(cid)

        # 4. Start spearmint-client
        client_cid = subprocess.check_output(
            [
                "podman", "run", "-d", "--rm",
                "--network", net_name,
                "-p", f"127.0.0.1:{client_port}:3000",
                "--read-only",
                "--tmpfs", "/tmp:rw,noexec,nosuid,size=16m",
                "--tmpfs", "/var/cache/nginx:rw,noexec,nosuid,size=32m",
                "--tmpfs", "/var/run:rw,noexec,nosuid,size=8m",
                "--tmpfs", "/etc/nginx/conf.d:rw,noexec,nosuid,size=4m",
                "-e", f"IDENTITY_UPSTREAM={net_name}-identity:3004",
                "-e", f"TENANCY_UPSTREAM={net_name}-tenancy:3002",
                "-e", f"STORAGE_UPSTREAM={net_name}-storage:3003",
                "-e", f"TICKETS_UPSTREAM={net_name}-tickets:3005",
                "-e", f"KNOWLEDGE_UPSTREAM={net_name}-knowledge:3006",
                "-e", f"INTEGRATIONS_UPSTREAM={net_name}-integrations:3007",
                "-e", f"ADMIN_UPSTREAM={net_name}-admin:3008",
                "-e", f"BASE_URL={client_url}",
                "-e", f"DASHBOARD_URL={client_url}",
                "-e", f"KNOWLEDGE_BASE_URL={client_url}/kb",
                "-e", "API_BASE_URL=/api/v2",
                CLIENT_IMAGE,
            ],
            text=True,
        ).strip()
        containers.append(client_cid)

        wait_http_200(f"{client_url}/readyz")
        wait_http_200(f"{client_url}/healthz/deep")
        wait_http_200(f"{client_url}/api/v2/identity/auth/config")
        wait_http_200(f"{client_url}/api/v2/tenancy/resolve")

        # 5. Seed tenant, BU (acme-eng), and a published KB article
        now = int(time.time())
        admin_tok = sign_es256(
            oidc_pem,
            OIDC_KID,
            {
                "iss": f"{idp_base}/oidc",
                "aud": OIDC_CLIENT_ID,
                "sub": "pw-admin-1",
                "email": "admin@barefootcoders.com",
                "name": "Admin User",
                "iat": now,
                "exp": now + 3600,
            },
        )
        st, acme = json_req(
            f"{client_url}/api/v2/tenancy/clients",
            "POST",
            admin_tok,
            {
                "name": "Acme Corp",
                "initialBusinessUnitName": "Acme Engineering",
                "initialBusinessUnitSlug": "acme-eng",
            },
        )
        assert st == 201, f"create client failed: {st} {acme}"
        # Bind 127.0.0.1 as a verified tenant domain for Acme Corp via the v2 Tenancy API
        st, dom = json_req(
            f"{client_url}/api/v2/tenancy/clients/{acme['id']}/domains",
            "POST",
            admin_tok,
            {"hostname": "127.0.0.1", "surface": "both"},
        )
        assert st == 201, f"create domain failed: {st} {dom}"
        st, _ = json_req(
            f"{client_url}/api/v2/tenancy/domains/{dom['id']}/override-verify",
            "POST",
            admin_tok,
            {"reason": "Playwright E2E local verification"},
        )
        assert st == 200, f"override-verify domain failed: {st}"
        st, kb = json_req(
            f"{client_url}/api/v2/knowledge/articles",
            "POST",
            admin_tok,
            {
                "clientId": acme["id"],
                "title": "Getting Started with Spearmint",
                "slug": "getting-started-with-spearmint",
                "body": "Welcome to the Spearmint knowledge base.",
                "published": True,
            },
        )
        assert st == 201, f"create KB failed: {st} {kb}"

        # 6. Run the portable Playwright container against the live stack
        print(f"Running containerized Playwright ({PLAYWRIGHT_IMAGE}) against {client_url}...", flush=True)
        res = subprocess.run(
            [
                "podman", "run", "--rm",
                "--network=host",
                "--ipc=host",
                "-e", f"E2E_BASE_URL={client_url}",
                PLAYWRIGHT_IMAGE,
            ]
        )
        return res.returncode
    finally:
        for cid in reversed(containers):
            subprocess.run(["podman", "rm", "-f", cid], stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
        subprocess.run(["podman", "network", "rm", "-f", net_name], stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
        if idp_srv:
            idp_srv.shutdown()
        shutil.rmtree(tmpdir, ignore_errors=True)


if __name__ == "__main__":
    sys.exit(main())

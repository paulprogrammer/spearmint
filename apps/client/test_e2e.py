#!/usr/bin/env python3
"""Full-stack local E2E test suite for Spearmint Client (runtime-config + tenant segregation + admin oversight + KB).

Spins up:
  - PostgreSQL 17
  - Prisma migrations (spearmint-migrate)
  - Spearmint v2 microservices (identity, tenancy, tickets, storage, knowledge, integrations, admin)
  - TWO instances of the SAME immutable `localhost/spearmint-client:0.4.4` image with
    different runtime environment configurations (no rebuild between environments):
      * Client A (staging-like): BASE_URL=https://staging.spearmint.example,
                                 KNOWLEDGE_BASE_URL=https://kb-staging.spearmint.example
      * Client B (prod-like):    BASE_URL=https://tickets.barefootcoders.com,
                                 KNOWLEDGE_BASE_URL=https://help.barefootcoders.com

Seeds realistic test data through the live frontend Nginx proxy:
  - 2 Tenants (Acme Corp with 2 BUs: acme-eng & acme-ops; Beta LLC with 1 BU: beta-sec)
  - Admin, internal staff, and 3 external portal users (Alice in acme-eng, Carol in acme-ops, Bob in beta-sec)
  - Segregated tickets across all 3 Business Units
  - Knowledge Base articles (2 published + 1 internal draft)

Verifies:
  1. Runtime-config immutability, no-store headers, and tripartite health probes (/livez, /readyz, /healthz/deep)
  2. Real headless Chromium SPA rendering of `/auth/login` and `/knowledge-base` against both
     Client A and Client B, confirming `window.__SPEARMINT_CONFIG__` drives live DOM links
  3. Tenant & Business Unit segregation for external portal users (Alice, Carol, Bob)
  4. Admin oversight across all tenants/BUs/tickets and Knowledge Base draft-vs-published governance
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

CLIENT_IMAGE = os.environ.get("CLIENT_IMAGE", "localhost/spearmint-client:0.6.3")
IDENTITY_IMAGE = os.environ.get("IDENTITY_IMAGE", "localhost/spearmint-identity:0.1.6")
TENANCY_IMAGE = os.environ.get("TENANCY_IMAGE", "localhost/spearmint-tenancy:0.1.11")
STORAGE_IMAGE = os.environ.get("STORAGE_IMAGE", "localhost/spearmint-storage:0.1.7")
TICKETS_IMAGE = os.environ.get("TICKETS_IMAGE", "localhost/spearmint-tickets:0.1.10")
KNOWLEDGE_IMAGE = os.environ.get("KNOWLEDGE_IMAGE", "localhost/spearmint-knowledge:0.1.9")
INTEGRATIONS_IMAGE = os.environ.get("INTEGRATIONS_IMAGE", "localhost/spearmint-integrations:0.1.7")
ADMIN_IMAGE = os.environ.get("ADMIN_IMAGE", "localhost/spearmint-admin:0.1.4")
MIGRATE_IMAGE = os.environ.get("MIGRATE_IMAGE", "localhost/spearmint-migrate:0.3.4")
PG_IMAGE = os.environ.get("PG_IMAGE", "docker.io/library/postgres:17-alpine")
CHROMIUM_BIN = os.environ.get("CHROMIUM_BIN", shutil.which("chromium-browser") or shutil.which("chromium") or "")
IAP_AUD = "/projects/12345/global/backendServices/spearmint"
OIDC_CLIENT_ID = "spearmint-portal"
IAP_KID = "client-e2e-iap-1"
OIDC_KID = "client-e2e-oidc-1"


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
    return pem_path, {"kty": "EC", "crv": "P-256", "alg": "ES256", "use": "sig", "kid": kid, "x": b64u(x), "y": b64u(y)}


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


def start_mock_idp(iap_jwk: dict, oidc_jwk: dict, host_alias: str):
    class Handler(http.server.BaseHTTPRequestHandler):
        def do_GET(self):
            base = f"http://{host_alias}:{self.server.server_address[1]}"
            if self.path == "/iap/jwks.json":
                body = json.dumps({"keys": [iap_jwk]}).encode()
            elif self.path == "/oidc/.well-known/openid-configuration":
                body = json.dumps({
                    "issuer": f"{base}/oidc",
                    "jwks_uri": f"{base}/oidc/jwks.json",
                    "token_endpoint": f"{base}/oidc/token",
                }).encode()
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

        def log_message(self, fmt, *args):
            pass

    srv = http.server.ThreadingHTTPServer(("0.0.0.0", 0), Handler)
    threading.Thread(target=srv.serve_forever, daemon=True).start()
    return srv, srv.server_address[1]


def free_port() -> int:
    with socket.socket() as s:
        s.bind(("127.0.0.1", 0))
        return s.getsockname()[1]


def wait_tcp(host: str, port: int, timeout: float = 30.0):
    deadline = time.time() + timeout
    while time.time() < deadline:
        try:
            with socket.create_connection((host, port), timeout=0.3):
                return
        except OSError:
            time.sleep(0.15)
    raise RuntimeError(f"Timed out waiting for {host}:{port}")


def wait_http_200(url: str, timeout: float = 30.0):
    deadline = time.time() + timeout
    last_err = None
    while time.time() < deadline:
        try:
            st, _, body = http_req(url)
            if st == 200:
                return
            last_err = f"status={st} body={body.decode('utf-8', errors='replace')[:300]}"
        except Exception as e:
            last_err = str(e)
        time.sleep(0.25)
    raise RuntimeError(f"Timed out waiting for 200 from {url}: {last_err}")


def http_req(url: str, method="GET", headers=None, data=None):
    r = urllib.request.Request(url, method=method, headers=headers or {}, data=data)
    try:
        with urllib.request.urlopen(r, timeout=15) as resp:
            return resp.status, {k.lower(): v for k, v in resp.headers.items()}, resp.read()
    except urllib.error.HTTPError as e:
        with e:
            return e.code, {k.lower(): v for k, v in e.headers.items()}, e.read()


def json_req(url: str, method="GET", token: str = None, payload=None, extra_headers=None):
    hdrs = {"Content-Type": "application/json", **(extra_headers or {})}
    if token:
        hdrs["Authorization"] = f"Bearer {token}"
    body = json.dumps(payload).encode() if payload is not None else None
    st, rh, raw = http_req(url, method=method, headers=hdrs, data=body)
    try:
        parsed = json.loads(raw) if raw else {}
    except json.JSONDecodeError:
        parsed = {"_raw": raw.decode("utf-8", errors="replace")}
    return st, rh, parsed


def dump_dom(
    url: str,
    virtual_time_budget_ms: int = 5000,
    session_cookie: str = None,
    extra_headers: dict = None,
) -> str:
    if not CHROMIUM_BIN:
        raise RuntimeError("No chromium binary found for DOM verification")
    if not session_cookie and not extra_headers:
        proc = subprocess.run(
            [
                CHROMIUM_BIN,
                "--headless=new",
                "--no-sandbox",
                "--disable-gpu",
                "--disable-dev-shm-usage",
                f"--virtual-time-budget={virtual_time_budget_ms}",
                "--dump-dom",
                url,
            ],
            stdout=subprocess.PIPE,
            stderr=subprocess.PIPE,
            text=True,
            timeout=30,
            check=True,
        )
        return proc.stdout

    # Authenticated DOM dump via Chromium DevTools Protocol (using Node 24 built-in WebSocket)
    cdp_port = free_port()
    user_dir = tempfile.mkdtemp(prefix="spearmint-chrome-")
    chrome = subprocess.Popen(
        [
            CHROMIUM_BIN,
            "--headless=new",
            "--no-sandbox",
            "--disable-gpu",
            "--disable-dev-shm-usage",
            f"--remote-debugging-port={cdp_port}",
            f"--user-data-dir={user_dir}",
            "about:blank",
        ],
        stdout=subprocess.DEVNULL,
        stderr=subprocess.DEVNULL,
    )
    try:
        wait_tcp("127.0.0.1", cdp_port, timeout=15.0)
        parsed = urllib.parse.urlparse(url)
        origin = f"{parsed.scheme}://{parsed.netloc}"
        node_script = """
const [cdpPort, targetUrl, origin, token, extraHdrsJson, waitMs] = process.argv.slice(1);
(async () => {
  const pages = await (await fetch(`http://127.0.0.1:${cdpPort}/json/list`)).json();
  const page = pages.find(p => p.type === 'page') || pages[0];
  const ws = new WebSocket(page.webSocketDebuggerUrl);
  await new Promise((res, rej) => { ws.onopen = res; ws.onerror = rej; });
  let id = 0;
  const pending = new Map();
  ws.onmessage = (ev) => {
    const msg = JSON.parse(ev.data);
    if (msg.id && pending.has(msg.id)) {
      const { resolve, reject } = pending.get(msg.id);
      pending.delete(msg.id);
      if (msg.error) reject(new Error(JSON.stringify(msg.error)));
      else resolve(msg.result);
    }
  };
  const send = (method, params = {}) => new Promise((resolve, reject) => {
    const cid = ++id;
    pending.set(cid, { resolve, reject });
    ws.send(JSON.stringify({ id: cid, method, params }));
  });
  await send('Network.enable');
  await send('Page.enable');
  const extraHdrs = JSON.parse(extraHdrsJson || '{}');
  if (Object.keys(extraHdrs).length > 0) {
    await send('Network.setExtraHTTPHeaders', { headers: extraHdrs });
  }
  if (token) {
    await send('Network.setCookie', { name: 'session', value: token, url: origin, path: '/' });
  }
  await send('Page.navigate', { url: targetUrl });
  await new Promise(r => setTimeout(r, Number(waitMs)));
  const evalRes = await send('Runtime.evaluate', {
    expression: 'JSON.stringify({ cfg: window.__SPEARMINT_CONFIG__, html: document.documentElement.outerHTML })',
    returnByValue: true,
  });
  process.stdout.write(evalRes.result.value);
  ws.close();
})().catch(err => { console.error(err); process.exit(1); });
"""
        proc = subprocess.run(
            ["node", "-e", node_script, str(cdp_port), url, origin, session_cookie or "", json.dumps(extra_headers or {}), str(virtual_time_budget_ms)],
            stdout=subprocess.PIPE,
            stderr=subprocess.PIPE,
            text=True,
            timeout=30,
            check=True,
        )
        return proc.stdout
    finally:
        chrome.terminate()
        try:
            chrome.wait(timeout=3)
        except subprocess.TimeoutExpired:
            chrome.kill()
        shutil.rmtree(user_dir, ignore_errors=True)


class FullStackRuntimeConfigE2ETests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.containers = []
        cls.net_name = f"spearmint-e2e-{os.getpid()}-{int(time.time())}"
        cls.tmpdir = tempfile.mkdtemp(prefix="spearmint-client-e2e-")
        cls.jwt_secret = base64.b64encode(os.urandom(32)).decode("ascii")
        cls.iap_pem, iap_jwk = generate_es256_key(cls.tmpdir, "iap", IAP_KID)
        cls.oidc_pem, oidc_jwk = generate_es256_key(cls.tmpdir, "oidc", OIDC_KID)
        cls.idp_srv, cls.idp_port = start_mock_idp(iap_jwk, oidc_jwk, "host.containers.internal")
        cls.idp_base = f"http://host.containers.internal:{cls.idp_port}"
        cls.oidc_issuer = f"{cls.idp_base}/oidc"

        try:
            subprocess.run(["podman", "network", "create", cls.net_name], check=True, stdout=subprocess.DEVNULL)

            # 1. Start Postgres 17 on isolated test network
            cls.pg_name = f"{cls.net_name}-pg"
            cls.pg_cid = subprocess.check_output(
                [
                    "podman", "run", "-d", "--rm",
                    "--network", cls.net_name,
                    "--name", cls.pg_name,
                    "-e", "POSTGRES_PASSWORD=testpass",
                    "-e", "POSTGRES_DB=spearmint",
                    PG_IMAGE,
                ],
                text=True,
            ).strip()
            cls.containers.append(cls.pg_cid)
            for _ in range(50):
                if subprocess.run(
                    ["podman", "exec", cls.pg_cid, "pg_isready", "-U", "postgres", "-d", "spearmint"],
                    stdout=subprocess.DEVNULL,
                    stderr=subprocess.DEVNULL,
                ).returncode == 0:
                    break
                time.sleep(0.2)

            cls.db_url = f"postgresql://postgres:testpass@{cls.pg_name}:5432/spearmint"

            # 2. Run Prisma migrations
            subprocess.run(
                [
                    "podman", "run", "--rm",
                    "--network", cls.net_name,
                    "-e", f"DATABASE_URL={cls.db_url}",
                    MIGRATE_IMAGE,
                ],
                check=True,
                stdout=subprocess.PIPE,
                stderr=subprocess.STDOUT,
                text=True,
            )

            # 3. Start ALL SIX v2 llmlang v2.0.3 microservices (zero v1 Node.js API!)
            common_v2_env = [
                "--network", cls.net_name,
                "--add-host=host.containers.internal:host-gateway",
                "-e", f"DATABASE_URL={cls.db_url}",
                "-e", f"IAP_AUDIENCE={IAP_AUD}",
                "-e", f"JOSE_IAP_JWKS_URL={cls.idp_base}/iap/jwks.json",
                "-e", f"OIDC_ISSUER={cls.oidc_issuer}",
                "-e", f"OIDC_AUDIENCE={OIDC_CLIENT_ID}",
                "-e", "JOSE_ALLOW_INSECURE_HTTP=1",
                "-e", "LLM_FETCH_ALLOW_PRIVATE_NET=1",
            ]

            cls.id_name = f"{cls.net_name}-identity"
            cls.id_cid = subprocess.check_output(
                [
                    "podman", "run", "-d", "--rm",
                    "--name", cls.id_name,
                    *common_v2_env,
                    "-e", "IDENTITY_PORT=3004",
                    "-e", "IAP_ENABLED=true",
                    "-e", "IAP_ALLOWED_DOMAINS=barefootcoders.com,admin.com",
                    "-e", "OIDC_ENABLED=true",
                    "-e", "LOCAL_LOGIN_ENABLED=true",
                    IDENTITY_IMAGE,
                ],
                text=True,
            ).strip()
            cls.containers.append(cls.id_cid)

            cls.kb_name = f"{cls.net_name}-knowledge"
            cls.kb_cid = subprocess.check_output(
                ["podman", "run", "-d", "--rm", "--name", cls.kb_name, *common_v2_env, "-e", "KNOWLEDGE_PORT=3006", KNOWLEDGE_IMAGE],
                text=True,
            ).strip()
            cls.containers.append(cls.kb_cid)

            cls.int_name = f"{cls.net_name}-integrations"
            cls.int_cid = subprocess.check_output(
                ["podman", "run", "-d", "--rm", "--name", cls.int_name, *common_v2_env, "-e", "INTEGRATIONS_PORT=3007", INTEGRATIONS_IMAGE],
                text=True,
            ).strip()
            cls.containers.append(cls.int_cid)

            cls.ten_name = f"{cls.net_name}-tenancy"
            cls.ten_cid = subprocess.check_output(
                ["podman", "run", "-d", "--rm", "--name", cls.ten_name, *common_v2_env, "-e", "TENANCY_PORT=3002", TENANCY_IMAGE],
                text=True,
            ).strip()
            cls.containers.append(cls.ten_cid)

            cls.st_name = f"{cls.net_name}-storage"
            cls.st_dir = tempfile.mkdtemp(prefix="spearmint-store-", dir=cls.tmpdir)
            os.chmod(cls.st_dir, 0o700)
            cls.st_cid = subprocess.check_output(
                [
                    "podman", "run", "-d", "--rm",
                    "--name", cls.st_name,
                    *common_v2_env,
                    "--userns=keep-id:uid=65532,gid=65534",
                    "-v", f"{cls.st_dir}:/var/lib/spearmint-store:rw,Z",
                    "-e", "STORAGE_PORT=3003",
                    "-e", "STORAGE_URL=file:///var/lib/spearmint-store",
                    STORAGE_IMAGE,
                ],
                text=True,
            ).strip()
            cls.containers.append(cls.st_cid)

            cls.tkt_name = f"{cls.net_name}-tickets"
            cls.tkt_cid = subprocess.check_output(
                ["podman", "run", "-d", "--rm", "--name", cls.tkt_name, *common_v2_env, "-e", "TICKETS_PORT=3005", TICKETS_IMAGE],
                text=True,
            ).strip()
            cls.containers.append(cls.tkt_cid)

            cls.adm_name = f"{cls.net_name}-admin"
            cls.adm_cid = subprocess.check_output(
                ["podman", "run", "-d", "--rm", "--name", cls.adm_name, *common_v2_env, "-e", "ADMIN_PORT=3008", ADMIN_IMAGE],
                text=True,
            ).strip()
            cls.containers.append(cls.adm_cid)

            # 4. Start TWO instances of the exact same immutable client image with DIFFERENT runtime configs
            cls.client_a_port = free_port()
            cls.client_a_cfg = {
                "BASE_URL": "https://staging.spearmint.example",
                "DASHBOARD_URL": "https://staging.spearmint.example/dashboard",
                "KNOWLEDGE_BASE_URL": "https://kb-staging.spearmint.example",
                "API_BASE_URL": "/api/v2",
            }
            cls.client_a_cid = subprocess.check_output(
                [
                    "podman", "run", "-d", "--rm",
                    "--network", cls.net_name,
                    "-p", f"127.0.0.1:{cls.client_a_port}:3000",
                    "--read-only",
                    "--tmpfs", "/tmp:rw,noexec,nosuid,size=16m",
                    "--tmpfs", "/var/cache/nginx:rw,noexec,nosuid,size=32m",
                    "--tmpfs", "/var/run:rw,noexec,nosuid,size=8m",
                    "--tmpfs", "/etc/nginx/conf.d:rw,noexec,nosuid,size=4m",
                    "-e", f"IDENTITY_UPSTREAM={cls.id_name}:3004",
                    "-e", f"TENANCY_UPSTREAM={cls.ten_name}:3002",
                    "-e", f"STORAGE_UPSTREAM={cls.st_name}:3003",
                    "-e", f"TICKETS_UPSTREAM={cls.tkt_name}:3005",
                    "-e", f"KNOWLEDGE_UPSTREAM={cls.kb_name}:3006",
                    "-e", f"INTEGRATIONS_UPSTREAM={cls.int_name}:3007",
                    "-e", f"ADMIN_UPSTREAM={cls.adm_name}:3008",
                    "-e", f"BASE_URL={cls.client_a_cfg['BASE_URL']}",
                    "-e", f"DASHBOARD_URL={cls.client_a_cfg['DASHBOARD_URL']}",
                    "-e", f"KNOWLEDGE_BASE_URL={cls.client_a_cfg['KNOWLEDGE_BASE_URL']}",
                    "-e", f"API_BASE_URL={cls.client_a_cfg['API_BASE_URL']}",
                    CLIENT_IMAGE,
                ],
                text=True,
            ).strip()
            cls.containers.append(cls.client_a_cid)

            cls.client_b_port = free_port()
            cls.client_b_cfg = {
                "BASE_URL": "https://tickets.barefootcoders.com",
                "DASHBOARD_URL": "https://tickets.barefootcoders.com/dashboard",
                "KNOWLEDGE_BASE_URL": "https://help.barefootcoders.com",
                "API_BASE_URL": "/api/v2",
            }
            cls.client_b_cid = subprocess.check_output(
                [
                    "podman", "run", "-d", "--rm",
                    "--network", cls.net_name,
                    "-p", f"127.0.0.1:{cls.client_b_port}:3000",
                    "--read-only",
                    "--tmpfs", "/tmp:rw,noexec,nosuid,size=16m",
                    "--tmpfs", "/var/cache/nginx:rw,noexec,nosuid,size=32m",
                    "--tmpfs", "/var/run:rw,noexec,nosuid,size=8m",
                    "--tmpfs", "/etc/nginx/conf.d:rw,noexec,nosuid,size=4m",
                    "-e", f"IDENTITY_UPSTREAM={cls.id_name}:3004",
                    "-e", f"TENANCY_UPSTREAM={cls.ten_name}:3002",
                    "-e", f"STORAGE_UPSTREAM={cls.st_name}:3003",
                    "-e", f"TICKETS_UPSTREAM={cls.tkt_name}:3005",
                    "-e", f"KNOWLEDGE_UPSTREAM={cls.kb_name}:3006",
                    "-e", f"INTEGRATIONS_UPSTREAM={cls.int_name}:3007",
                    "-e", f"ADMIN_UPSTREAM={cls.adm_name}:3008",
                    "-e", f"BASE_URL={cls.client_b_cfg['BASE_URL']}",
                    "-e", f"DASHBOARD_URL={cls.client_b_cfg['DASHBOARD_URL']}",
                    "-e", f"KNOWLEDGE_BASE_URL={cls.client_b_cfg['KNOWLEDGE_BASE_URL']}",
                    "-e", f"API_BASE_URL={cls.client_b_cfg['API_BASE_URL']}",
                    CLIENT_IMAGE,
                ],
                text=True,
            ).strip()
            cls.containers.append(cls.client_b_cid)

            cls.url_a = f"http://127.0.0.1:{cls.client_a_port}"
            cls.url_b = f"http://127.0.0.1:{cls.client_b_port}"
            wait_http_200(f"{cls.url_a}/readyz")
            wait_http_200(f"{cls.url_b}/readyz")
            wait_http_200(f"{cls.url_a}/api/v2/tenancy/resolve")

            # 5. Seed test data via Client A's Nginx proxy -> API -> Postgres
            cls._seed_test_data()
        except Exception:
            cls.tearDownClass()
            raise

    @classmethod
    def _iap_headers(cls, email: str) -> dict:
        now = int(time.time())
        tok = sign_es256(
            cls.iap_pem,
            IAP_KID,
            {"iss": "https://cloud.google.com/iap", "aud": IAP_AUD, "sub": f"iap:{email}", "email": email, "iat": now - 5, "exp": now + 600},
        )
        return {"x-goog-iap-jwt-assertion": tok}

    @classmethod
    def _oidc_token(cls, email: str) -> str:
        now = int(time.time())
        return sign_es256(
            cls.oidc_pem,
            OIDC_KID,
            {"iss": cls.oidc_issuer, "aud": OIDC_CLIENT_ID, "sub": f"oidc:{email}", "email": email, "iat": now - 5, "exp": now + 600},
        )

    @classmethod
    def _seed_test_data(cls):
        # Bootstrap initial admin user in Postgres and verify via v2 Identity
        subprocess.run(
            [
                "podman", "exec", cls.pg_cid, "psql", "-U", "postgres", "-d", "spearmint", "-c",
                "INSERT INTO \"User\" (\"id\", \"name\", \"email\", \"isAdmin\", \"external_user\", \"firstLogin\") "
                "VALUES ('u-admin', 'Admin User', 'admin@barefootcoders.com', true, false, false);",
            ],
            check=True,
            stdout=subprocess.DEVNULL,
        )
        cls.iap_admin = cls._iap_headers("admin@barefootcoders.com")
        cls.tok_admin = cls._oidc_token("admin@barefootcoders.com")

        # Create Tenants + Business Units via v2 Tenancy service
        st, _, acme = json_req(
            f"{cls.url_a}/api/v2/tenancy/clients",
            method="POST",
            extra_headers=cls.iap_admin,
            payload={
                "name": "Acme Corp",
                "email": "ops@acme.com",
                "contactName": "Acme IT",
                "initialBusinessUnitName": "Engineering",
                "initialBusinessUnitSlug": "acme-eng",
            },
        )
        assert st == 201, f"Create v2 Acme failed: {st} {acme}"
        cls.acme_client_id = acme["id"]
        cls.bu_acme_eng = acme["businessUnits"][0]["id"]

        st, _, acme_ops = json_req(
            f"{cls.url_a}/api/v2/tenancy/clients/{cls.acme_client_id}/business-units",
            method="POST",
            extra_headers=cls.iap_admin,
            payload={"name": "Operations", "slug": "acme-ops"},
        )
        assert st == 201, f"Create v2 Acme Ops BU failed: {st} {acme_ops}"
        cls.bu_acme_ops = acme_ops["id"]

        st, _, beta = json_req(
            f"{cls.url_a}/api/v2/tenancy/clients",
            method="POST",
            extra_headers=cls.iap_admin,
            payload={
                "name": "Beta LLC",
                "email": "sec@beta.com",
                "contactName": "Beta Security",
                "initialBusinessUnitName": "Security",
                "initialBusinessUnitSlug": "beta-sec",
            },
        )
        assert st == 201, f"Create v2 Beta failed: {st} {beta}"
        cls.beta_client_id = beta["id"]
        cls.bu_beta_sec = beta["businessUnits"][0]["id"]

        # Pre-stage external users into distinct Business Units via v2 Tenancy (zero v1 auth!)
        ext_users = [
            ("alice", "Alice Acme-Eng", "alice@acme.com", cls.bu_acme_eng),
            ("carol", "Carol Acme-Ops", "carol@acme.com", cls.bu_acme_ops),
            ("bob", "Bob Beta-Sec", "bob@beta.com", cls.bu_beta_sec),
        ]
        cls.tokens = {}
        cls.users = {}
        for key, name, email, bu_id in ext_users:
            st, _, mem = json_req(
                f"{cls.url_a}/api/v2/tenancy/business-units/{bu_id}/members",
                method="POST",
                extra_headers=cls.iap_admin,
                payload={"email": email, "name": name},
            )
            assert st == 201 and mem.get("userId"), f"Pre-stage {email} into BU {bu_id} via v2 failed: {st} {mem}"
            cls.tokens[key] = cls._oidc_token(email)
            cls.users[key] = {"id": mem["userId"], "email": email, "name": name}

        # Create segregated tickets across the 3 Business Units via v2 Tickets service
        def make_ticket(email, title, detail, bu_id):
            st, _, res = json_req(
                f"{cls.url_a}/api/v2/tickets/portal",
                method="POST",
                extra_headers=cls._iap_headers(email),
                payload={
                    "title": title,
                    "detail": detail,
                    "priority": "High",
                    "businessUnitId": bu_id,
                },
            )
            assert st == 201 and res.get("id"), f"Create v2 ticket '{title}' failed: {st} {res}"
            return res["id"]

        cls.t_acme_eng = make_ticket(
            "alice@acme.com",
            "Acme VPN outage in us-central1",
            "WireGuard tunnel flapping for engineering cluster.",
            cls.bu_acme_eng,
        )
        cls.t_acme_ops = make_ticket(
            "carol@acme.com",
            "Acme warehouse scanner sync",
            "Barcode scanners stuck on batch 42.",
            cls.bu_acme_ops,
        )
        cls.t_beta_sec = make_ticket(
            "bob@beta.com",
            "Beta SOC2 audit evidence request",
            "Need Q4 access review export for Beta LLC.",
            cls.bu_beta_sec,
        )

        # Provision white-label brands & verified CNAME custom domains for Acme & Beta
        st, _, _ = json_req(
            f"{cls.url_a}/api/v2/tenancy/clients/{cls.acme_client_id}/brand",
            method="PUT",
            extra_headers=cls.iap_admin,
            payload={
                "skin": {
                    "siteName": "Acme Support Center",
                    "title": "Acme Help Desk",
                    "subtitle": "Acme-branded guides and public ticket status.",
                    "primaryColor": "#1d4ed8",
                    "accentColor": "#3b82f6",
                },
            },
        )
        assert st == 200, f"Upsert Acme brand failed: {st}"

        for cid, host in ((cls.acme_client_id, "support.acme.com"), (cls.beta_client_id, "help.beta.io")):
            st, _, dom = json_req(
                f"{cls.url_a}/api/v2/tenancy/clients/{cid}/domains",
                method="POST",
                extra_headers=cls.iap_admin,
                payload={"hostname": host, "surface": "both"},
            )
            assert st == 201 and dom.get("id"), f"Create domain {host} failed: {st} {dom}"
            st, _, _ = json_req(
                f"{cls.url_a}/api/v2/tenancy/domains/{dom['id']}/override-verify",
                method="POST",
                extra_headers=cls.iap_admin,
                payload={"reason": "E2E test CNAME verification"},
            )
            assert st == 200, f"Override-verify domain {host} failed: {st}"

        # Mark Acme Eng ticket as public=true so it appears on Acme's anonymous public ticket browser
        st, _, _ = json_req(
            f"{cls.url_a}/api/v2/tickets/{cls.t_acme_eng}",
            method="PATCH",
            extra_headers=cls.iap_admin,
            payload={"public": True},
        )
        assert st == 200, f"Mark Acme Eng ticket public failed: {st}"

        # Approve a SendGrid connector via v2 Admin control plane
        st, _, conn = json_req(
            f"{cls.url_a}/api/v2/admin/connectors",
            method="POST",
            extra_headers=cls.iap_admin,
            payload={"channel": "email", "provider": "sendgrid", "displayName": "SendGrid Mail", "enabled": True},
        )
        assert st == 201 and conn.get("id"), f"Approve connector failed: {st} {conn}"

        # Create tenant-segregated Knowledge Base content via v2 Knowledge service (Acme: 2 published + 1 draft; Beta: 1 published)
        kb_articles = [
            (
                "kb_sso",
                {
                    "clientId": cls.acme_client_id,
                    "title": "Getting Started with Spearmint SSO",
                    "slug": "getting-started-sso",
                    "tags": ["sso", "oidc", "iap"],
                    "body": "# SSO Guide\nUse Google IAP for staff and Authentik OIDC for customer portals.",
                    "published": True,
                },
            ),
            (
                "kb_bu",
                {
                    "clientId": cls.acme_client_id,
                    "title": "Business Unit Access & Portal Guide",
                    "slug": "business-unit-portal-guide",
                    "tags": ["tenancy", "portal"],
                    "body": "# Tenant Isolation\nExternal users only view tickets scoped to their assigned Business Units.",
                    "published": True,
                },
            ),
            (
                "kb_draft",
                {
                    "clientId": cls.acme_client_id,
                    "title": "Internal Incident Escalation Runbook",
                    "slug": "internal-escalation-runbook",
                    "tags": ["internal", "sev1"],
                    "body": "# Draft Runbook\nConfidential internal escalation matrix.",
                    "published": False,
                },
            ),
            (
                "kb_beta",
                {
                    "clientId": cls.beta_client_id,
                    "title": "Beta Security Compliance FAQ",
                    "slug": "getting-started-sso",
                    "tags": ["security"],
                    "body": "# Beta FAQ\nBeta LLC exclusive security documentation.",
                    "published": True,
                },
            ),
        ]
        cls.kb_ids = {}
        for key, payload in kb_articles:
            st, _, res = json_req(
                f"{cls.url_a}/api/v2/knowledge/articles",
                method="POST",
                extra_headers=cls.iap_admin,
                payload=payload,
            )
            assert st == 201 and res.get("id"), f"Create v2 KB '{key}' failed: {st} {res}"
            cls.kb_ids[key] = res["id"]

        # Create a personal notebook via v2 Knowledge service
        st, _, nb = json_req(
            f"{cls.url_a}/api/v2/knowledge/notebooks",
            method="POST",
            extra_headers=cls.iap_admin,
            payload={"title": "Admin Migration Checklist", "note": "Track v2 service cutovers."},
        )
        assert st == 201 and nb.get("id"), f"Create v2 notebook failed: {st} {nb}"
        cls.admin_notebook_id = nb["id"]

        # Seed v2 Integrations: webhook + email source + per-user notification for Alice
        st, _, wh = json_req(
            f"{cls.url_a}/api/v2/integrations/webhooks",
            method="POST",
            extra_headers=cls.iap_admin,
            payload={
                "name": "PagerDuty Triage",
                "url": "https://hooks.example.com/triage",
                "event": "ticket_created",
                "active": True,
            },
        )
        assert st == 201 and wh.get("id"), f"Create v2 webhook failed: {st} {wh}"
        cls.webhook_id = wh["id"]

        st, _, es = json_req(
            f"{cls.url_a}/api/v2/integrations/email-sources",
            method="POST",
            extra_headers=cls.iap_admin,
            payload={
                "name": "Acme Support Inbox",
                "provider": "gmail_api",
                "defaultBusinessUnitId": cls.bu_acme_eng,
            },
        )
        assert st == 201 and es.get("id"), f"Create v2 email source failed: {st} {es}"
        cls.email_source_id = es["id"]

        # Insert an unread notification for Alice directly in Postgres for v2 notifications verification
        subprocess.run(
            [
                "podman", "exec", cls.pg_cid, "psql", "-U", "postgres", "-d", "spearmint", "-c",
                f"INSERT INTO \"notifications\" (\"id\", \"text\", \"read\", \"userId\", \"ticketId\") "
                f"VALUES ('notif-alice-1', 'Acme VPN ticket assigned', false, '{cls.users['alice']['id']}', '{cls.t_acme_eng}');",
            ],
            check=True,
            stdout=subprocess.DEVNULL,
        )

    @classmethod
    def tearDownClass(cls):
        for cid in reversed(cls.containers):
            subprocess.run(["podman", "stop", "-t", "2", cid], check=False, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
        subprocess.run(["podman", "network", "rm", "-f", cls.net_name], check=False, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
        if hasattr(cls, "idp_srv"):
            cls.idp_srv.shutdown()
            cls.idp_srv.server_close()
        shutil.rmtree(cls.tmpdir, ignore_errors=True)

    def test_01_runtime_config_immutability_and_health_probes(self):
        """Same immutable client image serves distinct runtime configs under read-only rootfs and passes all probes."""
        for base, expected_cfg in ((self.url_a, self.client_a_cfg), (self.url_b, self.client_b_cfg)):
            for path in ("/livez", "/readyz", "/healthz", "/healthz/shallow", "/healthz/deep"):
                st, _, body = http_req(base + path)
                self.assertEqual(st, 200, f"{base}{path} returned {st}: {body}")
                self.assertTrue(json.loads(body).get("healthy"))

            st, hdrs, raw = http_req(f"{base}/runtime-config.js")
            self.assertEqual(st, 200)
            self.assertIn("no-store", hdrs.get("cache-control", ""))
            js_text = raw.decode("utf-8")
            self.assertIn("window.__SPEARMINT_CONFIG__", js_text)
            for k, v in expected_cfg.items():
                self.assertIn(f'{k}: "{v}"', js_text)

        # Verify index.html loads /runtime-config.js before main module and contains zero baked staging URLs
        st, _, html = http_req(f"{self.url_a}/")
        self.assertEqual(st, 200)
        html_text = html.decode("utf-8")
        self.assertIn('<script src="/runtime-config.js"></script>', html_text)
        self.assertLess(
            html_text.index("/runtime-config.js"),
            html_text.index("/assets/"),
            "/runtime-config.js must load before the Vite module bundle",
        )
        self.assertNotIn("staging.spearmint.example", html_text)

    def test_02_chromium_spa_renders_runtime_config_and_kb(self):
        """Real headless Chromium executes /runtime-config.js and renders live env-specific links + KB content."""
        if not CHROMIUM_BIN:
            self.skipTest("chromium-browser not available")

        # Client A & Client B /auth/login: SSO-only (no local password form!), links to /kb and /public-tickets
        dom_a = dump_dom(f"{self.url_a}/auth/login")
        self.assertIn("Sign in with SSO", dom_a)
        self.assertIn('href="/kb"', dom_a)
        self.assertNotIn('type="password"', dom_a)

        # White-label CNAME public KB surface in Chromium (support.acme.com -> Acme brand + Acme articles, NOT Beta's!)
        acme_kb = json.loads(
            dump_dom(
                f"{self.url_a}/kb",
                virtual_time_budget_ms=2500,
                extra_headers={"X-Forwarded-Host": "support.acme.com"},
            )
        )
        self.assertEqual(acme_kb["cfg"], self.client_a_cfg)
        self.assertIn("Acme Support Center", acme_kb["html"])
        self.assertIn("Getting Started with Spearmint SSO", acme_kb["html"])
        self.assertIn("Business Unit Access &amp; Portal Guide", acme_kb["html"])
        self.assertNotIn("Internal Incident Escalation Runbook", acme_kb["html"])
        self.assertNotIn("Beta Security Compliance FAQ", acme_kb["html"])

        # White-label CNAME anonymous public tickets surface in Chromium (support.acme.com -> Acme public ticket only!)
        acme_pub_tkt = json.loads(
            dump_dom(
                f"{self.url_a}/public-tickets",
                virtual_time_budget_ms=2500,
                extra_headers={"X-Forwarded-Host": "support.acme.com"},
            )
        )
        self.assertIn("Acme VPN outage in us-central1", acme_pub_tkt["html"])
        self.assertNotIn("Beta SOC2 audit evidence request", acme_pub_tkt["html"])

        # Authenticated Admin on Client A: /admin/platform (backed by v2 Admin + Tenancy + Integrations)
        admin_plat = json.loads(
            dump_dom(
                f"{self.url_a}/admin/platform",
                virtual_time_budget_ms=2500,
                session_cookie=self.tok_admin,
                extra_headers=self.iap_admin,
            )
        )
        self.assertIn("Platform Control Plane", admin_plat["html"])
        self.assertIn("SendGrid Mail", admin_plat["html"])
        self.assertIn("support.acme.com", admin_plat["html"])

        # Authenticated Admin on Client A: /admin/knowledge-base (backed by v2 Knowledge) shows ALL 4 articles across both tenants
        admin_kb = json.loads(
            dump_dom(
                f"{self.url_a}/admin/knowledge-base",
                virtual_time_budget_ms=2500,
                session_cookie=self.tok_admin,
                extra_headers=self.iap_admin,
            )
        )
        self.assertIn("Getting Started with Spearmint SSO", admin_kb["html"])
        self.assertIn("Internal Incident Escalation Runbook", admin_kb["html"])
        self.assertIn("Beta Security Compliance FAQ", admin_kb["html"])

        # Authenticated Admin on Client A: /documents (backed by v2 Knowledge notebooks) renders seeded notebook
        admin_docs = json.loads(
            dump_dom(
                f"{self.url_a}/documents",
                virtual_time_budget_ms=2500,
                session_cookie=self.tok_admin,
                extra_headers=self.iap_admin,
            )
        )
        self.assertIn("Admin Migration Checklist", admin_docs["html"])

        # Authenticated Admin on Client A: /admin/webhooks (backed by v2 Integrations) renders seeded webhook
        admin_wh = json.loads(
            dump_dom(
                f"{self.url_a}/admin/webhooks",
                virtual_time_budget_ms=2500,
                session_cookie=self.tok_admin,
                extra_headers=self.iap_admin,
            )
        )
        self.assertIn("PagerDuty Triage", admin_wh["html"])

        # Authenticated Admin on Client A: /admin/clients (backed by v2 Tenancy) renders both tenants
        admin_clients = json.loads(
            dump_dom(
                f"{self.url_a}/admin/clients",
                virtual_time_budget_ms=2500,
                session_cookie=self.tok_admin,
                extra_headers=self.iap_admin,
            )
        )
        self.assertIn("Acme Corp", admin_clients["html"])
        self.assertIn("Beta LLC", admin_clients["html"])

        # Authenticated External Portal User Alice (acme-eng): /portal/issues (backed by v2 Tickets) renders only Acme Eng ticket
        alice_portal = json.loads(
            dump_dom(
                f"{self.url_a}/portal/issues",
                virtual_time_budget_ms=2500,
                session_cookie=self.tokens["alice"],
                extra_headers=self._iap_headers("alice@acme.com"),
            )
        )
        self.assertIn("Acme VPN outage in us-central1", alice_portal["html"])
        self.assertNotIn("Acme warehouse scanner sync", alice_portal["html"])
        self.assertNotIn("Beta SOC2 audit evidence request", alice_portal["html"])

    def test_03_tenant_and_bu_segregation(self):
        """External portal users see only their own BU's tickets (v2 Tickets: 403 sibling BU, 404 cross-tenant)."""
        iap_alice = self._iap_headers("alice@acme.com")
        iap_carol = self._iap_headers("carol@acme.com")
        iap_bob = self._iap_headers("bob@beta.com")

        # Alice (acme-eng)
        st, _, res = json_req(f"{self.url_a}/api/v2/tickets/portal", extra_headers=iap_alice)
        self.assertEqual(st, 200)
        self.assertEqual({t["id"] for t in res.get("items", [])}, {self.t_acme_eng})
        self.assertEqual(json_req(f"{self.url_a}/api/v2/tickets/portal/{self.t_acme_eng}", extra_headers=iap_alice)[0], 200)
        self.assertEqual(json_req(f"{self.url_a}/api/v2/tickets/portal/{self.t_acme_ops}", extra_headers=iap_alice)[0], 403)
        self.assertEqual(json_req(f"{self.url_a}/api/v2/tickets/portal/{self.t_beta_sec}", extra_headers=iap_alice)[0], 404)

        # Carol (acme-ops)
        st, _, res = json_req(f"{self.url_a}/api/v2/tickets/portal", extra_headers=iap_carol)
        self.assertEqual(st, 200)
        self.assertEqual({t["id"] for t in res.get("items", [])}, {self.t_acme_ops})
        self.assertEqual(json_req(f"{self.url_a}/api/v2/tickets/portal/{self.t_acme_eng}", extra_headers=iap_carol)[0], 403)
        self.assertEqual(json_req(f"{self.url_a}/api/v2/tickets/portal/{self.t_beta_sec}", extra_headers=iap_carol)[0], 404)

        # Bob (beta-sec)
        st, _, res = json_req(f"{self.url_b}/api/v2/tickets/portal", extra_headers=iap_bob)
        self.assertEqual(st, 200)
        self.assertEqual({t["id"] for t in res.get("items", [])}, {self.t_beta_sec})
        self.assertEqual(json_req(f"{self.url_b}/api/v2/tickets/portal/{self.t_acme_eng}", extra_headers=iap_bob)[0], 404)
        self.assertEqual(json_req(f"{self.url_b}/api/v2/tickets/portal/{self.t_acme_ops}", extra_headers=iap_bob)[0], 404)

        # v2 Storage tenant isolation: Alice uploads attachment -> Alice downloads 200, Carol (sibling BU) 403, Bob (cross-tenant) 404
        boundary = "----SpearmintClientE2EStorage99"
        payload_bytes = b"ACME-VPN-LOGS-CONFIDENTIAL"
        mbody = (
            f"--{boundary}\r\n"
            f'Content-Disposition: form-data; name="file"; filename="vpn.log"\r\n'
            f"Content-Type: text/plain\r\n\r\n"
        ).encode() + payload_bytes + f"\r\n--{boundary}--\r\n".encode()
        st, _, raw = http_req(
            f"{self.url_a}/api/v2/storage/tickets/{self.t_acme_eng}/files",
            method="POST",
            headers={**self._iap_headers("alice@acme.com"), "Content-Type": f"multipart/form-data; boundary={boundary}"},
            data=mbody,
        )
        self.assertEqual(st, 201, f"Alice v2 upload failed: {st} {raw}")
        file_id = json.loads(raw)["id"]

        st, _, dl = http_req(
            f"{self.url_a}/api/v2/storage/files/{file_id}/download",
            headers=self._iap_headers("alice@acme.com"),
        )
        self.assertEqual(st, 200)
        self.assertEqual(dl, payload_bytes)
        self.assertEqual(
            http_req(f"{self.url_a}/api/v2/storage/files/{file_id}/download", headers=self._iap_headers("carol@acme.com"))[0],
            403,
        )
        self.assertEqual(
            http_req(f"{self.url_b}/api/v2/storage/files/{file_id}/download", headers=self._iap_headers("bob@beta.com"))[0],
            404,
        )
        self.assertEqual(
            http_req(f"{self.url_a}/api/v2/storage/files/{file_id}", method="DELETE", headers=self._iap_headers("alice@acme.com"))[0],
            403,
        )
        self.assertEqual(
            http_req(f"{self.url_a}/api/v2/storage/files/{file_id}", method="DELETE", headers=self.iap_admin)[0],
            204,
        )

    def test_04_admin_oversight_and_knowledge_base_governance(self):
        """Admin has full cross-tenant visibility across clients, BUs, tickets, and KB drafts."""
        # Admin sees both tenants via v2 Tenancy; external user blocked (403)
        st, _, clients_res = json_req(f"{self.url_a}/api/v2/tenancy/clients", extra_headers=self.iap_admin)
        self.assertEqual(st, 200)
        client_names = {c["name"] for c in clients_res.get("items", [])}
        self.assertTrue({"Acme Corp", "Beta LLC"}.issubset(client_names))
        self.assertEqual(
            json_req(f"{self.url_a}/api/v2/tenancy/clients", extra_headers=self._iap_headers("alice@acme.com"))[0],
            403,
        )

        # Admin sees all 3 Business Units via v2 Tenancy
        st, _, acme_bus = json_req(f"{self.url_a}/api/v2/tenancy/clients/{self.acme_client_id}/business-units", extra_headers=self.iap_admin)
        st2, _, beta_bus = json_req(f"{self.url_a}/api/v2/tenancy/clients/{self.beta_client_id}/business-units", extra_headers=self.iap_admin)
        self.assertEqual(st, 200)
        self.assertEqual(st2, 200)
        bu_slugs = {b["slug"] for b in (acme_bus.get("items", []) + beta_bus.get("items", []))}
        self.assertEqual(bu_slugs, {"acme-eng", "acme-ops", "beta-sec"})

        # Admin can read all 3 tickets across both tenants + metrics via v2 Tickets
        st, _, metrics = json_req(f"{self.url_a}/api/v2/tickets/metrics", extra_headers=self.iap_admin)
        self.assertEqual(st, 200)
        self.assertGreaterEqual(metrics.get("open", 0), 3)
        for tid in (self.t_acme_eng, self.t_acme_ops, self.t_beta_sec):
            st, _, t_res = json_req(f"{self.url_a}/api/v2/tickets/{tid}", extra_headers=self.iap_admin)
            self.assertEqual(st, 200, f"Admin failed to read v2 ticket {tid}: {t_res}")

        # Public v2 KB & Public v2 Tickets: fail-closed 404 on unmapped host, CNAME-segregated on Acme vs Beta!
        self.assertEqual(json_req(f"{self.url_a}/api/v2/knowledge/public/articles")[0], 404)
        self.assertEqual(json_req(f"{self.url_a}/api/v2/tickets/public")[0], 404)

        acme_cname = {"X-Forwarded-Host": "support.acme.com"}
        beta_cname = {"X-Forwarded-Host": "help.beta.io"}

        st, _, pub_all = json_req(f"{self.url_a}/api/v2/knowledge/public/articles", extra_headers=acme_cname)
        self.assertEqual(st, 200)
        pub_slugs = {a["slug"] for a in pub_all.get("items", [])}
        self.assertEqual(pub_slugs, {"getting-started-sso", "business-unit-portal-guide"})
        self.assertTrue(all(a["clientId"] == self.acme_client_id for a in pub_all.get("items", [])))

        st, _, beta_pub = json_req(f"{self.url_a}/api/v2/knowledge/public/articles/getting-started-sso", extra_headers=beta_cname)
        self.assertEqual(st, 200)
        self.assertEqual(beta_pub["clientId"], self.beta_client_id)
        self.assertIn("Beta LLC", beta_pub["body"])

        self.assertEqual(json_req(f"{self.url_a}/api/v2/knowledge/public/articles/internal-escalation-runbook", extra_headers=acme_cname)[0], 404)

        # Public tickets: Acme CNAME sees Acme's public ticket (PII stripped); Beta CNAME sees 0 and 404 on Acme's ID
        st, _, acme_pub_tkts = json_req(f"{self.url_a}/api/v2/tickets/public", extra_headers=acme_cname)
        self.assertEqual(st, 200)
        self.assertEqual([t["id"] for t in acme_pub_tkts.get("items", [])], [self.t_acme_eng])
        self.assertNotIn("requesterEmail", acme_pub_tkts["items"][0])
        self.assertEqual(json_req(f"{self.url_a}/api/v2/tickets/public", extra_headers=beta_cname)[2]["items"], [])
        self.assertEqual(json_req(f"{self.url_a}/api/v2/tickets/public/{self.t_acme_eng}", extra_headers=beta_cname)[0], 404)

        # v2 Admin control plane: admin gets 200, external user gets 403
        st, _, plat = json_req(f"{self.url_a}/api/v2/admin/platform", extra_headers=self.iap_admin)
        self.assertEqual(st, 200)
        self.assertFalse(plat["infrastructure"]["localLoginEnabled"])
        self.assertEqual(json_req(f"{self.url_a}/api/v2/admin/platform", extra_headers=self._iap_headers("alice@acme.com"))[0], 403)

        # Admin v2 KB endpoint exposes all 4 articles across both tenants (including draft); external users get 403
        st, _, adm_kb = json_req(f"{self.url_a}/api/v2/knowledge/articles", extra_headers=self.iap_admin)
        self.assertEqual(st, 200)
        self.assertEqual(len(adm_kb.get("items", [])), 4)
        self.assertEqual(
            json_req(f"{self.url_a}/api/v2/knowledge/articles", extra_headers=self._iap_headers("alice@acme.com"))[0],
            403,
        )

        # v2 Identity: auth config discovery, profile verification, and admin-only users directory
        st, _, auth_cfg = json_req(f"{self.url_a}/api/v2/identity/auth/config")
        self.assertEqual(st, 200)
        self.assertTrue(auth_cfg["iap"]["enabled"])
        self.assertTrue(auth_cfg["oidc"]["enabled"])

        st, _, alice_prof = json_req(f"{self.url_a}/api/v2/identity/profile", token=self.tokens["alice"])
        self.assertEqual(st, 200)
        self.assertTrue(alice_prof["isExternal"])
        self.assertEqual([b["slug"] for b in alice_prof["businessUnits"]], ["acme-eng"])

        st, _, users_res = json_req(f"{self.url_a}/api/v2/identity/users", extra_headers=self.iap_admin)
        self.assertEqual(st, 200)
        self.assertTrue({"admin@barefootcoders.com", "alice@acme.com", "carol@acme.com", "bob@beta.com"}.issubset({u["email"] for u in users_res.get("items", [])}))
        self.assertEqual(json_req(f"{self.url_a}/api/v2/identity/users", token=self.tokens["alice"])[0], 403)

        # v2 Integrations: admin sees webhook & email source; external user blocked (403); per-user notification isolation
        st, _, whs = json_req(f"{self.url_a}/api/v2/integrations/webhooks", extra_headers=self.iap_admin)
        self.assertEqual(st, 200)
        self.assertEqual([w["name"] for w in whs.get("items", [])], ["PagerDuty Triage"])
        self.assertEqual(
            json_req(f"{self.url_a}/api/v2/integrations/webhooks", extra_headers=self._iap_headers("alice@acme.com"))[0],
            403,
        )
        st, _, poll = json_req(
            f"{self.url_a}/api/v2/integrations/email-sources/{self.email_source_id}/poll",
            method="POST",
            extra_headers=self.iap_admin,
        )
        self.assertEqual(st, 202)
        self.assertTrue(poll.get("accepted"))

        # Alice sees her notification; Bob cannot mark Alice's notification read (404)
        st, _, an = json_req(f"{self.url_a}/api/v2/integrations/notifications", extra_headers=self._iap_headers("alice@acme.com"))
        self.assertEqual(st, 200)
        self.assertEqual(an.get("unreadCount"), 1)
        self.assertEqual(
            json_req(
                f"{self.url_a}/api/v2/integrations/notifications/notif-alice-1/read",
                method="POST",
                extra_headers=self._iap_headers("bob@beta.com"),
            )[0],
            404,
        )

    def test_05_logout_clears_session_and_closes_portal(self):
        """Logging out via the UI clears the HttpOnly session cookie, redirects to /auth/login, and revokes portal access."""
        if not CHROMIUM_BIN:
            self.skipTest("chromium-browser not available")

        cdp_port = free_port()
        user_dir = tempfile.mkdtemp(prefix="spearmint-logout-e2e-")
        chrome = subprocess.Popen(
            [
                CHROMIUM_BIN,
                "--headless=new",
                "--no-sandbox",
                "--disable-gpu",
                "--disable-dev-shm-usage",
                f"--remote-debugging-port={cdp_port}",
                f"--user-data-dir={user_dir}",
                "about:blank",
            ],
            stdout=subprocess.DEVNULL,
            stderr=subprocess.DEVNULL,
        )
        try:
            wait_tcp("127.0.0.1", cdp_port, timeout=15.0)
            node_script = r"""
const [cdpPort, baseUrl, token] = process.argv.slice(1);
(async () => {
  const pages = await (await fetch(`http://127.0.0.1:${cdpPort}/json/list`)).json();
  const page = pages.find(p => p.type === 'page') || pages[0];
  const ws = new WebSocket(page.webSocketDebuggerUrl);
  await new Promise((res, rej) => { ws.onopen = res; ws.onerror = rej; });
  let id = 0;
  const pending = new Map();
  ws.onmessage = (ev) => {
    const msg = JSON.parse(ev.data);
    if (msg.id && pending.has(msg.id)) {
      const { resolve, reject } = pending.get(msg.id);
      pending.delete(msg.id);
      if (msg.error) reject(new Error(JSON.stringify(msg.error)));
      else resolve(msg.result);
    }
  };
  const send = (method, params = {}) => new Promise((resolve, reject) => {
    const cid = ++id;
    pending.set(cid, { resolve, reject });
    ws.send(JSON.stringify({ id: cid, method, params }));
  });
  const evalJs = async (expression) => (await send('Runtime.evaluate', { expression, returnByValue: true })).result.value;
  const wait = (ms) => new Promise(r => setTimeout(r, ms));

  await send('Page.enable');
  await send('Network.enable');
  // 1. Seed signed-in HttpOnly session cookie via CDP and open /portal
  await send('Network.setCookie', {
    name: 'session',
    value: token,
    url: baseUrl,
    path: '/',
    httpOnly: true,
    sameSite: 'Lax',
  });
  await send('Page.navigate', { url: `${baseUrl}/portal` });
  await wait(2500);
  const portalUrl = await evalJs("window.location.href");
  if (!portalUrl.includes("/portal")) throw new Error("Failed to stay on /portal before logout: " + portalUrl);
  const jsVisibleCookie = await evalJs("document.cookie");
  if (jsVisibleCookie.includes("session=")) throw new Error("Expected HttpOnly session cookie to be hidden from document.cookie");

  // 2. Open AccountDropdown and click Log out
  const opened = await evalJs(`(() => {
    const btn = document.querySelector('[data-testid="account-menu-trigger"]');
    if (!btn) return false;
    btn.dispatchEvent(new PointerEvent('pointerdown', { bubbles: true, button: 0, ctrlKey: false }));
    btn.click();
    return true;
  })()`);
  if (!opened) throw new Error("Account menu trigger not found on /portal");
  await wait(500);
  const clickedLogout = await evalJs(`(() => {
    const item = document.querySelector('[data-testid="logout-btn"]');
    if (!item) return false;
    item.click();
    return true;
  })()`);
  if (!clickedLogout) throw new Error("Logout button not found in dropdown");
  await wait(2000);

  const afterLogoutUrl = await evalJs("window.location.href");
  const { cookies } = await send('Network.getCookies', { urls: [baseUrl] });
  const remainingSession = cookies.find(c => c.name === 'session' && c.value);
  if (!afterLogoutUrl.includes("/auth/login")) throw new Error("Expected redirect to /auth/login after logout, got: " + afterLogoutUrl);
  if (remainingSession) throw new Error("Expected HttpOnly session cookie to be cleared, got: " + JSON.stringify(remainingSession));

  // 3. Revisiting /portal MUST bounce back to /auth/login (session closed)
  await send('Page.navigate', { url: `${baseUrl}/portal` });
  await wait(2500);
  const revisitUrl = await evalJs("window.location.href");
  if (!revisitUrl.includes("/auth/login")) throw new Error("Portal still accessible after logout: " + revisitUrl);

  // 4. /public-tickets MUST revert to "Sign In to Submit"
  await send('Page.navigate', { url: `${baseUrl}/public-tickets` });
  await wait(1500);
  const pubText = await evalJs("document.body.innerText");
  if (!pubText.includes("Sign In to Submit")) throw new Error("Expected 'Sign In to Submit' after logout");

  process.stdout.write(JSON.stringify({ ok: true, afterLogoutUrl, revisitUrl }));
  ws.close();
})().catch(e => { console.error(e); process.exit(1); });
"""
            out = subprocess.check_output(
                ["node", "-e", node_script, str(cdp_port), self.url_a, self.tokens["alice"]],
                text=True,
                timeout=35,
            )
            self.assertTrue(json.loads(out)["ok"])
        finally:
            chrome.terminate()
            try:
                chrome.wait(timeout=3)
            except subprocess.TimeoutExpired:
                chrome.kill()
            shutil.rmtree(user_dir, ignore_errors=True)


if __name__ == "__main__":
    unittest.main(verbosity=2)

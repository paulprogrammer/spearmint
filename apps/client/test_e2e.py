#!/usr/bin/env python3
"""Full-stack local E2E test suite for Spearmint Client (runtime-config + tenant segregation + admin oversight + KB).

Spins up:
  - PostgreSQL 17
  - Prisma migrations (pepperminto-migrate)
  - Spearmint API (pepperminto-api)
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
import json
import os
import shutil
import socket
import subprocess
import tempfile
import time
import unittest
import urllib.error
import urllib.parse
import urllib.request

CLIENT_IMAGE = os.environ.get("CLIENT_IMAGE", "localhost/spearmint-client:0.4.4")
API_IMAGE = os.environ.get(
    "API_IMAGE",
    "us-central1-docker.pkg.dev/bfc-sbx-pcw-g-adcf-0e2b/bfc-apps/pepperminto-api:0.3.1",
)
MIGRATE_IMAGE = os.environ.get(
    "MIGRATE_IMAGE",
    "us-central1-docker.pkg.dev/bfc-sbx-pcw-g-adcf-0e2b/bfc-apps/pepperminto-migrate:0.3.1",
)
PG_IMAGE = os.environ.get("PG_IMAGE", "docker.io/library/postgres:17-alpine")
CHROMIUM_BIN = os.environ.get("CHROMIUM_BIN", shutil.which("chromium-browser") or shutil.which("chromium") or "")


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


def json_req(url: str, method="GET", token: str = None, payload=None):
    hdrs = {"Content-Type": "application/json"}
    if token:
        hdrs["Authorization"] = f"Bearer {token}"
    body = json.dumps(payload).encode() if payload is not None else None
    st, rh, raw = http_req(url, method=method, headers=hdrs, data=body)
    try:
        parsed = json.loads(raw) if raw else {}
    except json.JSONDecodeError:
        parsed = {"_raw": raw.decode("utf-8", errors="replace")}
    return st, rh, parsed


def dump_dom(url: str, virtual_time_budget_ms: int = 5000, session_cookie: str = None) -> str:
    if not CHROMIUM_BIN:
        raise RuntimeError("No chromium binary found for DOM verification")
    if not session_cookie:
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
const [cdpPort, targetUrl, origin, token, waitMs] = process.argv.slice(1);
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
  await send('Network.setCookie', { name: 'session', value: token, url: origin, path: '/' });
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
            ["node", "-e", node_script, str(cdp_port), url, origin, session_cookie, str(virtual_time_budget_ms)],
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

            # 3. Start Spearmint API (Fastify v1 on port 3001)
            cls.api_name = f"{cls.net_name}-api"
            cls.api_port = free_port()
            cls.api_cid = subprocess.check_output(
                [
                    "podman", "run", "-d", "--rm",
                    "--network", cls.net_name,
                    "--name", cls.api_name,
                    "-p", f"127.0.0.1:{cls.api_port}:3001",
                    "--tmpfs", "/app/uploads:rw,noexec,nosuid,mode=1777,size=32m",
                    "-e", f"DATABASE_URL={cls.db_url}",
                    "-e", f"SECRET={cls.jwt_secret}",
                    "-e", "LOCAL_LOGIN_ENABLED=true",
                    "-e", "SKIP_STARTUP_MIGRATIONS=true",
                    "-e", "NODE_ENV=production",
                    API_IMAGE,
                ],
                text=True,
            ).strip()
            cls.containers.append(cls.api_cid)
            wait_http_200(f"http://127.0.0.1:{cls.api_port}/readyz", timeout=15.0)

            # 4. Start TWO instances of the exact same immutable client image with DIFFERENT runtime configs
            cls.client_a_port = free_port()
            cls.client_a_cfg = {
                "BASE_URL": "https://staging.spearmint.example",
                "DASHBOARD_URL": "https://staging.spearmint.example/dashboard",
                "KNOWLEDGE_BASE_URL": "https://kb-staging.spearmint.example",
                "API_BASE_URL": "/api/v1",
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
                    "-e", f"API_UPSTREAM={cls.api_name}:3001",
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
                "API_BASE_URL": "/api/v1",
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
                    "-e", f"API_UPSTREAM={cls.api_name}:3001",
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

            # 5. Seed test data via Client A's Nginx proxy -> API -> Postgres
            cls._seed_test_data()
        except Exception:
            cls.tearDownClass()
            raise

    @classmethod
    def _login(cls, email: str, password: str) -> tuple[str, dict]:
        st, _, data = json_req(
            f"{cls.url_a}/api/v1/auth/login",
            method="POST",
            payload={"email": email, "password": password},
        )
        assert st == 200 and data.get("token"), f"Login failed for {email}: {st} {data}"
        return data["token"], data["user"]

    @classmethod
    def _seed_test_data(cls):
        # Admin login (bootstrapped by pepperminto-api)
        cls.tok_admin, cls.admin_user = cls._login("admin@admin.com", "1234")

        # Create Tenants + Business Units
        st, _, acme = json_req(
            f"{cls.url_a}/api/v1/client/create",
            method="POST",
            token=cls.tok_admin,
            payload={
                "name": "Acme Corp",
                "email": "ops@acme.com",
                "contactName": "Acme IT",
                "initialBusinessUnitName": "Engineering",
                "initialBusinessUnitSlug": "acme-eng",
            },
        )
        assert st in (200, 201), f"Create Acme failed: {st} {acme}"
        cls.acme_client_id = acme["client"]["id"]
        cls.bu_acme_eng = acme["businessUnit"]["id"]

        st, _, acme_ops = json_req(
            f"{cls.url_a}/api/v1/clients/{cls.acme_client_id}/business-units",
            method="POST",
            token=cls.tok_admin,
            payload={"name": "Operations", "slug": "acme-ops"},
        )
        assert st in (200, 201), f"Create Acme Ops BU failed: {st} {acme_ops}"
        cls.bu_acme_ops = acme_ops["businessUnit"]["id"]

        st, _, beta = json_req(
            f"{cls.url_a}/api/v1/client/create",
            method="POST",
            token=cls.tok_admin,
            payload={
                "name": "Beta LLC",
                "email": "sec@beta.com",
                "contactName": "Beta Security",
                "initialBusinessUnitName": "Security",
                "initialBusinessUnitSlug": "beta-sec",
            },
        )
        assert st in (200, 201), f"Create Beta failed: {st} {beta}"
        cls.beta_client_id = beta["client"]["id"]
        cls.bu_beta_sec = beta["businessUnit"]["id"]

        # Register external users and assign them to distinct Business Units
        ext_users = [
            ("alice", "Alice Acme-Eng", "alice@acme.com", "AlicePass123!", cls.bu_acme_eng),
            ("carol", "Carol Acme-Ops", "carol@acme.com", "CarolPass123!", cls.bu_acme_ops),
            ("bob", "Bob Beta-Sec", "bob@beta.com", "BobPass123!", cls.bu_beta_sec),
        ]
        cls.tokens = {}
        cls.users = {}
        for key, name, email, pw, bu_id in ext_users:
            st, _, reg = json_req(
                f"{cls.url_a}/api/v1/auth/user/register/external",
                method="POST",
                token=cls.tok_admin,
                payload={"name": name, "email": email, "password": pw},
            )
            assert st in (200, 201), f"Register {email} failed: {st} {reg}"
            tok, usr = cls._login(email, pw)
            cls.tokens[key] = tok
            cls.users[key] = usr

            st, _, mem = json_req(
                f"{cls.url_a}/api/v1/business-units/{bu_id}/members",
                method="POST",
                token=cls.tok_admin,
                payload={"userId": usr["id"]},
            )
            assert st in (200, 201), f"Assign {email} to BU {bu_id} failed: {st} {mem}"

        # Create segregated tickets across the 3 Business Units
        def make_ticket(tok, title, detail, bu_id, client_id, email, name):
            st, _, res = json_req(
                f"{cls.url_a}/api/v1/ticket/create",
                method="POST",
                token=tok,
                payload={
                    "title": title,
                    "detail": detail,
                    "priority": "High",
                    "type": "support",
                    "name": name,
                    "email": email,
                    "businessUnitId": bu_id,
                    "company": {"id": client_id},
                },
            )
            assert st in (200, 201) and res.get("id"), f"Create ticket '{title}' failed: {st} {res}"
            return res["id"]

        cls.t_acme_eng = make_ticket(
            cls.tokens["alice"],
            "Acme VPN outage in us-central1",
            "WireGuard tunnel flapping for engineering cluster.",
            cls.bu_acme_eng,
            cls.acme_client_id,
            "alice@acme.com",
            "Alice Acme-Eng",
        )
        cls.t_acme_ops = make_ticket(
            cls.tokens["carol"],
            "Acme warehouse scanner sync",
            "Barcode scanners stuck on batch 42.",
            cls.bu_acme_ops,
            cls.acme_client_id,
            "carol@acme.com",
            "Carol Acme-Ops",
        )
        cls.t_beta_sec = make_ticket(
            cls.tokens["bob"],
            "Beta SOC2 audit evidence request",
            "Need Q4 access review export for Beta LLC.",
            cls.bu_beta_sec,
            cls.beta_client_id,
            "bob@beta.com",
            "Bob Beta-Sec",
        )

        # Create Knowledge Base content (2 published, 1 internal draft)
        kb_articles = [
            (
                "kb_sso",
                {
                    "title": "Getting Started with Spearmint SSO",
                    "slug": "getting-started-sso",
                    "author": "Barefoot Support",
                    "tags": "sso, oidc, iap",
                    "body": "# SSO Guide\nUse Google IAP for staff and Authentik OIDC for customer portals.",
                    "published": True,
                },
            ),
            (
                "kb_bu",
                {
                    "title": "Business Unit Access & Portal Guide",
                    "slug": "business-unit-portal-guide",
                    "author": "Barefoot Support",
                    "tags": "tenancy, portal",
                    "body": "# Tenant Isolation\nExternal users only view tickets scoped to their assigned Business Units.",
                    "published": True,
                },
            ),
            (
                "kb_draft",
                {
                    "title": "Internal Incident Escalation Runbook",
                    "slug": "internal-escalation-runbook",
                    "author": "SRE On-Call",
                    "tags": "internal, sev1",
                    "body": "# Draft Runbook\nConfidential internal escalation matrix.",
                    "published": False,
                },
            ),
        ]
        cls.kb_ids = {}
        for key, payload in kb_articles:
            st, _, res = json_req(
                f"{cls.url_a}/api/v1/knowledge-base",
                method="POST",
                token=cls.tok_admin,
                payload=payload,
            )
            assert st in (200, 201) and res.get("success"), f"Create KB '{key}' failed: {st} {res}"
            cls.kb_ids[key] = res["article"]["id"]

    @classmethod
    def tearDownClass(cls):
        for cid in reversed(cls.containers):
            subprocess.run(["podman", "stop", "-t", "2", cid], check=False, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
        subprocess.run(["podman", "network", "rm", "-f", cls.net_name], check=False, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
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

        # Client A login page -> Help Center link points to staging KB URL
        dom_a = dump_dom(f"{self.url_a}/auth/login")
        self.assertIn(f'href="{self.client_a_cfg["KNOWLEDGE_BASE_URL"]}"', dom_a)
        self.assertNotIn(self.client_b_cfg["KNOWLEDGE_BASE_URL"], dom_a)

        # Client B login page (same image!) -> Help Center link points to prod KB URL
        dom_b = dump_dom(f"{self.url_b}/auth/login")
        self.assertIn(f'href="{self.client_b_cfg["KNOWLEDGE_BASE_URL"]}"', dom_b)
        self.assertNotIn(self.client_a_cfg["KNOWLEDGE_BASE_URL"], dom_b)

        # Authenticated Admin on Client A: /knowledge-base shows published articles & hides draft
        kb_payload = json.loads(dump_dom(f"{self.url_a}/knowledge-base", virtual_time_budget_ms=2500, session_cookie=self.tok_admin))
        self.assertEqual(kb_payload["cfg"], self.client_a_cfg)
        self.assertIn("Getting Started with Spearmint SSO", kb_payload["html"])
        self.assertIn("Business Unit Access &amp; Portal Guide", kb_payload["html"])
        self.assertNotIn("Internal Incident Escalation Runbook", kb_payload["html"])

        # Authenticated Admin on Client A: /admin/knowledge-base shows ALL 3 articles (including draft)
        admin_kb = json.loads(dump_dom(f"{self.url_a}/admin/knowledge-base", virtual_time_budget_ms=2500, session_cookie=self.tok_admin))
        self.assertIn("Getting Started with Spearmint SSO", admin_kb["html"])
        self.assertIn("Internal Incident Escalation Runbook", admin_kb["html"])

        # Authenticated External Portal User Alice (acme-eng): /portal/issues renders only Acme Eng ticket
        alice_portal = json.loads(dump_dom(f"{self.url_a}/portal/issues", virtual_time_budget_ms=2500, session_cookie=self.tokens["alice"]))
        self.assertIn("Acme VPN outage in us-central1", alice_portal["html"])
        self.assertNotIn("Acme warehouse scanner sync", alice_portal["html"])
        self.assertNotIn("Beta SOC2 audit evidence request", alice_portal["html"])

    def test_03_tenant_and_bu_segregation(self):
        """External portal users see only their own BU's tickets and are blocked from other tenants and sibling BUs."""
        # Alice (acme-eng)
        st, _, res = json_req(f"{self.url_a}/api/v1/tickets/user/external", token=self.tokens["alice"])
        self.assertEqual(st, 200)
        alice_ids = {t["id"] for t in res.get("tickets", [])}
        self.assertEqual(alice_ids, {self.t_acme_eng})

        # Alice can open her own ticket, blocked on Carol (same tenant, different BU) and Bob (different tenant)
        self.assertEqual(json_req(f"{self.url_a}/api/v1/ticket/{self.t_acme_eng}", token=self.tokens["alice"])[0], 200)
        self.assertEqual(json_req(f"{self.url_a}/api/v1/ticket/{self.t_acme_ops}", token=self.tokens["alice"])[0], 403)
        self.assertEqual(json_req(f"{self.url_a}/api/v1/ticket/{self.t_beta_sec}", token=self.tokens["alice"])[0], 403)

        # Carol (acme-ops)
        st, _, res = json_req(f"{self.url_a}/api/v1/tickets/user/external", token=self.tokens["carol"])
        self.assertEqual(st, 200)
        self.assertEqual({t["id"] for t in res.get("tickets", [])}, {self.t_acme_ops})
        self.assertEqual(json_req(f"{self.url_a}/api/v1/ticket/{self.t_acme_eng}", token=self.tokens["carol"])[0], 403)
        self.assertEqual(json_req(f"{self.url_a}/api/v1/ticket/{self.t_beta_sec}", token=self.tokens["carol"])[0], 403)

        # Bob (beta-sec)
        st, _, res = json_req(f"{self.url_b}/api/v1/tickets/user/external", token=self.tokens["bob"])
        self.assertEqual(st, 200)
        self.assertEqual({t["id"] for t in res.get("tickets", [])}, {self.t_beta_sec})
        self.assertEqual(json_req(f"{self.url_b}/api/v1/ticket/{self.t_acme_eng}", token=self.tokens["bob"])[0], 403)
        self.assertEqual(json_req(f"{self.url_b}/api/v1/ticket/{self.t_acme_ops}", token=self.tokens["bob"])[0], 403)

    def test_04_admin_oversight_and_knowledge_base_governance(self):
        """Admin has full cross-tenant visibility across clients, BUs, tickets, and KB drafts."""
        # Admin sees both tenants
        st, _, clients_res = json_req(f"{self.url_a}/api/v1/clients/all", token=self.tok_admin)
        self.assertEqual(st, 200)
        client_names = {c["name"] for c in clients_res.get("clients", [])}
        self.assertTrue({"Acme Corp", "Beta LLC"}.issubset(client_names))

        # Admin sees all 3 Business Units
        st, _, bus_res = json_req(f"{self.url_a}/api/v1/business-units/all", token=self.tok_admin)
        self.assertEqual(st, 200)
        bu_slugs = {b["slug"] for b in bus_res.get("businessUnits", [])}
        self.assertTrue({"acme-eng", "acme-ops", "beta-sec"}.issubset(bu_slugs))

        # Admin can read all 3 tickets across both tenants
        for tid in (self.t_acme_eng, self.t_acme_ops, self.t_beta_sec):
            st, _, t_res = json_req(f"{self.url_a}/api/v1/ticket/{tid}", token=self.tok_admin)
            self.assertEqual(st, 200, f"Admin failed to read ticket {tid}: {t_res}")

        # Public KB shows only published articles and supports search; hides draft
        st, _, pub_all = json_req(f"{self.url_a}/api/v1/knowledge-base/public")
        self.assertEqual(st, 200)
        pub_slugs = {a["slug"] for a in pub_all.get("articles", [])}
        self.assertEqual(pub_slugs, {"getting-started-sso", "business-unit-portal-guide"})

        st, _, pub_q = json_req(f"{self.url_a}/api/v1/knowledge-base/public?q=SSO")
        self.assertEqual(st, 200)
        self.assertEqual([a["slug"] for a in pub_q.get("articles", [])], ["getting-started-sso"])

        self.assertEqual(json_req(f"{self.url_a}/api/v1/knowledge-base/public/internal-escalation-runbook")[0], 404)

        # Admin KB endpoint exposes all 3 articles (including draft)
        st, _, adm_kb = json_req(f"{self.url_a}/api/v1/knowledge-base/all", token=self.tok_admin)
        self.assertEqual(st, 200)
        adm_slugs = {a["slug"] for a in adm_kb.get("articles", [])}
        self.assertEqual(
            adm_slugs,
            {"getting-started-sso", "business-unit-portal-guide", "internal-escalation-runbook"},
        )


if __name__ == "__main__":
    unittest.main(verbosity=2)

#!/usr/bin/env python3
"""Declarative local OIDC/JWKS simulator for Spearmint v2 development.

Zero external dependencies (Python 3 stdlib + openssl).
Accepts ANY email address (no password) on /authorize, maps email domain or
CNAME host to a Business Unit group (`bu:<slug>`), and mints a real ES256-signed
OIDC id_token so all 7 v2 llmlang services perform real cryptographic JWT
verification and automatic JIT user/BU provisioning.
"""

import base64
import html
import http.server
import json
import os
import secrets
import subprocess
import tempfile
import time
import urllib.parse

PORT = int(os.environ.get("MOCK_AUTH_PORT", "9000"))
ISSUER = os.environ.get("MOCK_AUTH_ISSUER", f"http://mock-auth:{PORT}")
PUBLIC_URL = os.environ.get("MOCK_AUTH_PUBLIC_URL", f"http://localhost:{PORT}")
AUDIENCE = os.environ.get("OIDC_AUDIENCE", "spearmint-local")
DEFAULT_BU = os.environ.get("DEFAULT_BU", "sandbox")
KID = "local-dev-es256-1"


def parse_domain_map(raw: str) -> dict:
    out = {}
    for pair in raw.split(","):
        pair = pair.strip()
        if "=" in pair:
            k, v = pair.split("=", 1)
            out[k.strip().lower()] = v.strip()
    return out


DOMAIN_BU_MAP = parse_domain_map(
    os.environ.get(
        "DOMAIN_BU_MAP",
        "acme.com=acme-eng,acme.localhost=acme-eng,beta.io=beta-sec,beta.com=beta-sec,beta.localhost=beta-sec",
    )
)


def b64u(data: bytes) -> str:
    return base64.urlsafe_b64encode(data).rstrip(b"=").decode("ascii")


def generate_es256_key():
    tmpdir = tempfile.mkdtemp(prefix="spearmint-mock-auth-")
    pem_path = os.path.join(tmpdir, "ec.pem")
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
    jwks = {
        "keys": [
            {
                "kty": "EC",
                "crv": "P-256",
                "alg": "ES256",
                "use": "sig",
                "kid": KID,
                "x": b64u(x),
                "y": b64u(y),
            }
        ]
    }
    return pem_path, jwks


def der_to_raw_p256(der: bytes) -> bytes:
    idx = 2
    r_len = der[idx + 1]
    r = der[idx + 2 : idx + 2 + r_len]
    idx = idx + 2 + r_len
    s_len = der[idx + 1]
    s = der[idx + 2 : idx + 2 + s_len]
    return r[-32:].rjust(32, b"\x00") + s[-32:].rjust(32, b"\x00")


PEM_PATH, JWKS = generate_es256_key()
CODES: dict[str, dict] = {}


def sign_jwt(claims: dict) -> str:
    hdr = b64u(json.dumps({"alg": "ES256", "typ": "JWT", "kid": KID}, separators=(",", ":")).encode())
    pay = b64u(json.dumps(claims, separators=(",", ":")).encode())
    signing_input = f"{hdr}.{pay}".encode("ascii")
    proc = subprocess.run(
        ["openssl", "dgst", "-sha256", "-sign", PEM_PATH],
        input=signing_input,
        stdout=subprocess.PIPE,
        stderr=subprocess.PIPE,
        check=True,
    )
    return f"{hdr}.{pay}.{b64u(der_to_raw_p256(proc.stdout))}"


def resolve_groups(email: str, redirect_uri: str, bu_override: str) -> list[str]:
    if bu_override and bu_override != "auto":
        return [f"bu:{bu_override}"] if bu_override != "none" else []
    email_domain = email.split("@", 1)[1].lower() if "@" in email else ""
    if email_domain in DOMAIN_BU_MAP:
        return [f"bu:{DOMAIN_BU_MAP[email_domain]}"]
    host = (urllib.parse.urlparse(redirect_uri).hostname or "").lower()
    if host in DOMAIN_BU_MAP:
        return [f"bu:{DOMAIN_BU_MAP[host]}"]
    return [f"bu:{DEFAULT_BU}"] if DEFAULT_BU else []


def render_login_page(redirect_uri: str, state: str) -> bytes:
    host = (urllib.parse.urlparse(redirect_uri).hostname or "localhost").lower()
    inferred_bu = DOMAIN_BU_MAP.get(host, DEFAULT_BU)
    page = f"""<!doctype html>
<html lang="en">
<head>
  <meta charset="utf-8" />
  <meta name="viewport" content="width=device-width, initial-scale=1" />
  <title>Spearmint Local Simulated SSO</title>
  <style>
    body {{ font-family: system-ui, -apple-system, sans-serif; background: #0f172a; color: #e2e8f0; display: grid; place-items: center; min-height: 100vh; margin: 0; padding: 1rem; }}
    .card {{ background: #1e293b; border: 1px solid #334155; border-radius: 12px; padding: 24px; width: 100%; max-width: 440px; box-shadow: 0 12px 32px rgba(0,0,0,.35); }}
    h1 {{ margin: 0 0 6px; font-size: 1.25rem; }}
    p {{ margin: 0 0 16px; font-size: .875rem; color: #94a3b8; }}
    label {{ display: block; font-size: .8rem; font-weight: 600; margin: 12px 0 4px; color: #cbd5e1; }}
    input, select {{ width: 100%; box-sizing: border-box; padding: 10px 12px; border-radius: 8px; border: 1px solid #475569; background: #0f172a; color: #f8fafc; font-size: .95rem; }}
    button.primary {{ margin-top: 16px; width: 100%; padding: 10px 14px; border: 0; border-radius: 8px; background: #0d9488; color: #fff; font-weight: 600; font-size: .95rem; cursor: pointer; }}
    button.primary:hover {{ background: #0f766e; }}
    .chips {{ display: flex; flex-wrap: wrap; gap: 6px; margin-top: 14px; }}
    .chip {{ background: #334155; color: #e2e8f0; border: 0; border-radius: 999px; padding: 5px 10px; font-size: .75rem; cursor: pointer; }}
    .chip:hover {{ background: #475569; }}
    .hint {{ margin-top: 12px; font-size: .75rem; color: #94a3b8; }}
  </style>
</head>
<body>
  <div class="card">
    <h1>Simulated Local SSO (No Password)</h1>
    <p>Type any email to sign in and auto-provision. Origin: <code>{html.escape(host)}</code></p>
    <form method="POST" action="/authorize">
      <input type="hidden" name="redirect_uri" value="{html.escape(redirect_uri)}" />
      <input type="hidden" name="state" value="{html.escape(state)}" />
      <label for="email">Email Address</label>
      <input id="email" name="email" type="email" required autofocus placeholder="fred@nowhere.net" />
      <label for="name">Display Name (optional)</label>
      <input id="name" name="name" type="text" placeholder="Auto-derived from email" />
      <label for="bu">Tenant / Business Unit Binding</label>
      <select id="bu" name="bu">
        <option value="auto">Auto by email domain / host (default: {html.escape(inferred_bu)})</option>
        <option value="acme-eng">Acme Corp / Engineering (acme-eng)</option>
        <option value="acme-ops">Acme Corp / Operations (acme-ops)</option>
        <option value="beta-sec">Beta LLC / Security (beta-sec)</option>
        <option value="sandbox">Sandbox Tenant (sandbox)</option>
        <option value="none">None (seeded internal staff/admin only)</option>
      </select>
      <button class="primary" type="submit">Continue as Email</button>
    </form>
    <div class="chips">
      <button class="chip" type="button" onclick="pick('admin@barefootcoders.com','Platform Admin','none')">Admin</button>
      <button class="chip" type="button" onclick="pick('staff@barefootcoders.com','Support Staff','none')">Staff</button>
      <button class="chip" type="button" onclick="pick('alice@acme.com','Alice Acme','auto')">alice@acme.com</button>
      <button class="chip" type="button" onclick="pick('bob@beta.io','Bob Beta','auto')">bob@beta.io</button>
      <button class="chip" type="button" onclick="pick('fred@nowhere.net','Fred Nowhere','auto')">fred@nowhere.net</button>
    </div>
    <div class="hint">
      <code>@acme.com</code> or <code>acme.localhost</code> &rarr; Acme tenant &middot;
      <code>@beta.io</code> or <code>beta.localhost</code> &rarr; Beta tenant &middot;
      Any other email &rarr; auto-provisioned in Sandbox tenant.
    </div>
  </div>
  <script>
    function pick(em, nm, bu) {{
      document.getElementById('email').value = em;
      document.getElementById('name').value = nm;
      document.getElementById('bu').value = bu;
    }}
  </script>
</body>
</html>"""
    return page.encode("utf-8")


class Handler(http.server.BaseHTTPRequestHandler):
    def _send(self, status: int, content_type: str, body: bytes):
        self.send_response(status)
        self.send_header("Content-Type", content_type)
        self.send_header("Content-Length", str(len(body)))
        self.send_header("Cache-Control", "no-store")
        self.end_headers()
        self.wfile.write(body)

    def do_GET(self):
        parsed = urllib.parse.urlparse(self.path)
        if parsed.path in ("/livez", "/readyz", "/healthz"):
            self._send(200, "application/json", b'{"status":"ok","healthy":true}')
            return
        if parsed.path == "/.well-known/openid-configuration":
            doc = {
                "issuer": ISSUER,
                "jwks_uri": f"{ISSUER}/jwks.json",
                "authorization_endpoint": f"{PUBLIC_URL}/authorize",
                "token_endpoint": f"{ISSUER}/token",
                "response_types_supported": ["code"],
                "subject_types_supported": ["public"],
                "id_token_signing_alg_values_supported": ["ES256"],
            }
            self._send(200, "application/json", json.dumps(doc).encode())
            return
        if parsed.path == "/jwks.json":
            self._send(200, "application/json", json.dumps(JWKS).encode())
            return
        if parsed.path == "/authorize":
            qs = urllib.parse.parse_qs(parsed.query)
            redirect_uri = qs.get("redirect_uri", ["http://localhost:3000/auth/oidc"])[0]
            state = qs.get("state", ["local"])[0]
            self._send(200, "text/html; charset=utf-8", render_login_page(redirect_uri, state))
            return
        self._send(404, "application/json", b'{"error":"not_found"}')

    def do_POST(self):
        length = int(self.headers.get("Content-Length", "0"))
        raw = self.rfile.read(length).decode("utf-8", errors="replace")
        form = urllib.parse.parse_qs(raw)
        parsed = urllib.parse.urlparse(self.path)

        if parsed.path == "/authorize":
            email = (form.get("email", [""])[0] or "").strip().lower()
            name = (form.get("name", [""])[0] or "").strip() or email.split("@", 1)[0]
            bu_override = (form.get("bu", ["auto"])[0] or "auto").strip()
            redirect_uri = form.get("redirect_uri", ["http://localhost:3000/auth/oidc"])[0]
            state = form.get("state", ["local"])[0]
            if not email or "@" not in email:
                self._send(400, "text/plain", b"Valid email is required")
                return
            code = secrets.token_urlsafe(24)
            CODES[code] = {
                "email": email,
                "name": name,
                "groups": resolve_groups(email, redirect_uri, bu_override),
            }
            sep = "&" if "?" in redirect_uri else "?"
            dest = f"{redirect_uri}{sep}code={urllib.parse.quote(code)}&state={urllib.parse.quote(state)}"
            self.send_response(302)
            self.send_header("Location", dest)
            self.end_headers()
            return

        if parsed.path == "/token":
            code = form.get("code", [""])[0]
            entry = CODES.pop(code, None)
            if not entry:
                self._send(400, "application/json", b'{"error":"invalid_grant"}')
                return
            now = int(time.time())
            claims = {
                "iss": ISSUER,
                "aud": AUDIENCE,
                "sub": f"mock:{entry['email']}",
                "email": entry["email"],
                "name": entry["name"],
                "groups": entry["groups"],
                "iat": now - 5,
                "exp": now + 86400,
            }
            tok = sign_jwt(claims)
            resp = {
                "access_token": tok,
                "id_token": tok,
                "token_type": "Bearer",
                "expires_in": 86400,
            }
            self._send(200, "application/json", json.dumps(resp).encode())
            return

        self._send(404, "application/json", b'{"error":"not_found"}')

    def log_message(self, fmt, *args):
        print(f"[mock-auth] {self.address_string()} - {fmt % args}", flush=True)


if __name__ == "__main__":
    srv = http.server.ThreadingHTTPServer(("0.0.0.0", PORT), Handler)
    print(f"[mock-auth] listening on :{PORT} (issuer={ISSUER}, public={PUBLIC_URL})", flush=True)
    srv.serve_forever()

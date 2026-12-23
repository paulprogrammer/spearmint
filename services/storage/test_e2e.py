#!/usr/bin/env python3
"""Dual-backend integration & contract test suite for Spearmint Storage (/api/v2/storage).

Runs the full storage contract against BOTH `llmlang` storage backends:
  1. FileBackendStorageTests — `file://` local filesystem backend
  2. GcsBackendStorageTests  — `gs://` backend via `fsouza/fake-gcs-server`

Usage:
  python3 services/storage/test_e2e.py                    # run both file:// and gs://
  python3 -m unittest services.storage.test_e2e -k File   # file:// only (no fake-gcs-server)
  python3 -m unittest services.storage.test_e2e -k Gcs    # gs:// only
"""

import base64
import hashlib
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

IMAGE = os.environ.get("STORAGE_IMAGE", "localhost/spearmint-storage:0.1.7")
PG_IMAGE = os.environ.get("PG_IMAGE", "docker.io/library/postgres:17-alpine")
GCS_IMAGE = os.environ.get("GCS_IMAGE", "docker.io/fsouza/fake-gcs-server:latest")
BUCKET = "spearmint-attachments"
IAP_AUD = "/projects/12345/global/backendServices/spearmint"
KID = "test-iap-ec-1"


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
    jwk = {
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
    return pem_path, jwk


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


def sign_iap_jwt(pem_path: str, email: str) -> str:
    now = int(time.time())
    hdr = b64u(json.dumps({"alg": "ES256", "typ": "JWT", "kid": KID}, separators=(",", ":")).encode())
    payload = b64u(
        json.dumps(
            {
                "iss": "https://cloud.google.com/iap",
                "aud": IAP_AUD,
                "sub": f"accounts.google.com:{email}",
                "email": email,
                "iat": now - 5,
                "exp": now + 300,
            },
            separators=(",", ":"),
        ).encode()
    )
    signing_input = f"{hdr}.{payload}".encode("ascii")
    proc = subprocess.run(
        ["openssl", "dgst", "-sha256", "-sign", pem_path],
        input=signing_input,
        stdout=subprocess.PIPE,
        stderr=subprocess.PIPE,
        check=True,
    )
    return f"{hdr}.{payload}.{b64u(der_sig_to_raw_p256(proc.stdout))}"


def start_mock_server(jwks_doc: dict):
    body_jwks = json.dumps(jwks_doc).encode()
    body_tok = json.dumps({"access_token": "fake-gcs-token", "expires_in": 3600, "token_type": "Bearer"}).encode()

    class Handler(http.server.BaseHTTPRequestHandler):
        def do_GET(self):
            if self.path == "/jwks.json":
                self.send_response(200)
                self.send_header("Content-Type", "application/json")
                self.send_header("Cache-Control", "max-age=300")
                self.send_header("Content-Length", str(len(body_jwks)))
                self.end_headers()
                self.wfile.write(body_jwks)
            elif self.path.startswith("/computeMetadata/v1/instance/service-accounts/default/token"):
                self.send_response(200)
                self.send_header("Content-Type", "application/json")
                self.send_header("Content-Length", str(len(body_tok)))
                self.end_headers()
                self.wfile.write(body_tok)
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


def build_multipart(field: str, filename: str, content_type: str, payload: bytes):
    boundary = "----SpearmintTestBoundary7MA4YWxkTrZu0gW"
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

INSERT INTO "Client" ("id", "name") VALUES ('c-acme', 'Acme Corp'), ('c-other', 'Other Co');
INSERT INTO "BusinessUnit" ("id", "clientId", "name", "slug") VALUES
  ('bu-acme', 'c-acme', 'Acme Eng', 'acme-eng'),
  ('bu-acme-ops', 'c-acme', 'Acme Ops', 'acme-ops'),
  ('bu-other', 'c-other', 'Other Ops', 'other-ops');
INSERT INTO "User" ("id", "name", "email", "isAdmin", "external_user") VALUES
  ('u-staff', 'Staff', 'staff@barefootcoders.com', false, false),
  ('u-alice', 'Alice', 'alice@acme.com', false, true),
  ('u-carol', 'Carol', 'carol@acme.com', false, true),
  ('u-bob', 'Bob', 'bob@other.com', false, true),
  ('u-none', 'NoBU', 'unassigned@nowhere.com', false, true);
INSERT INTO "UserBusinessUnit" ("userId", "businessUnitId", "source") VALUES
  ('u-alice', 'bu-acme', 'manual'),
  ('u-carol', 'bu-acme-ops', 'manual'),
  ('u-bob', 'bu-other', 'manual');
INSERT INTO "Ticket" ("id", "title", "email", "businessUnitId") VALUES
  ('t-acme-1', 'Printer on fire', 'alice@acme.com', 'bu-acme');
"""


class SharedInfra:
    """Module-level Postgres + IAP JWKS / GCE metadata mock shared across backend suites."""

    started = False
    tmpdir = None
    pem_path = None
    mock_srv = None
    mock_port = None
    pg_cid = None
    pg_port = None

    @classmethod
    def start(cls):
        if cls.started:
            return
        cls.tmpdir = tempfile.mkdtemp(prefix="spearmint-storage-suite-")
        cls.pem_path, jwks = generate_es256_key(cls.tmpdir)
        cls.mock_srv, cls.mock_port = start_mock_server(jwks)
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
        cls.started = True

    @classmethod
    def reset_files(cls):
        subprocess.run(
            ["podman", "exec", cls.pg_cid, "psql", "-h", "127.0.0.1", "-p", str(cls.pg_port), "-U", "postgres", "-d", "spearmint", "-c", 'DELETE FROM "TicketFile";'],
            check=True,
            stdout=subprocess.DEVNULL,
        )

    @classmethod
    def stop(cls):
        if not cls.started:
            return
        if cls.pg_cid:
            subprocess.run(["podman", "stop", "-t", "2", cls.pg_cid], check=False, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
        if cls.mock_srv:
            cls.mock_srv.shutdown()
            cls.mock_srv.server_close()
        if cls.tmpdir:
            shutil.rmtree(cls.tmpdir, ignore_errors=True)
        cls.started = False


def tearDownModule():
    SharedInfra.stop()


class StorageContractMixin:
    """Shared contract assertions executed identically against both file:// and gs:// backends."""

    base_url: str
    tok_staff: dict
    tok_alice: dict
    tok_bob: dict
    tok_none: dict

    def assert_backend_object_exists(self, ticket_id: str, file_id: str, expected: bytes):
        raise NotImplementedError

    def assert_backend_object_missing(self, ticket_id: str, file_id: str):
        raise NotImplementedError

    def test_01_health_and_readiness_probes(self):
        for path in ("/livez", "/healthz", "/healthz/shallow", "/readyz", "/healthz/deep"):
            st, _, body = http_req(self.base_url + path)
            self.assertEqual(st, 200, f"{path} failed: {st} {body}")
            data = json.loads(body)
            self.assertTrue(data["healthy"])

    def test_02_unauthenticated_returns_401_problem_details(self):
        st, hdrs, body = http_req(f"{self.base_url}/api/v2/storage/tickets/t-acme-1/files")
        self.assertEqual(st, 401)
        self.assertIn("application/problem+json", hdrs.get("Content-Type", ""))
        data = json.loads(body)
        for k in ("type", "title", "status", "detail", "code"):
            self.assertIn(k, data)
        self.assertEqual(data["code"], "unauthorized")

    def test_03_bu_scoping_and_missing_ticket(self):
        # Cross-tenant (Bob in Other Co) and unassigned (NoBU) -> 404 (no existence leak)
        for tok in (self.tok_none, self.tok_bob):
            st, _, _ = http_req(f"{self.base_url}/api/v2/storage/tickets/t-acme-1/files", headers=tok)
            self.assertEqual(st, 404)

        # Same tenant (Carol in Acme Ops), different BU -> 403
        st, _, _ = http_req(f"{self.base_url}/api/v2/storage/tickets/t-acme-1/files", headers=self.tok_carol)
        self.assertEqual(st, 403)

        st, _, _ = http_req(f"{self.base_url}/api/v2/storage/tickets/no-such-ticket/files", headers=self.tok_staff)
        self.assertEqual(st, 404)

    def test_04_upload_missing_file_part_returns_400(self):
        ct, mbody = build_multipart("other_field", "ignored.txt", "text/plain", b"hello")
        st, hdrs, body = http_req(
            f"{self.base_url}/api/v2/storage/tickets/t-acme-1/files",
            method="POST",
            headers={**self.tok_alice, "Content-Type": ct},
            data=mbody,
        )
        self.assertEqual(st, 400)
        self.assertIn("application/problem+json", hdrs.get("Content-Type", ""))
        self.assertEqual(json.loads(body)["code"], "missing_file")

    def test_05_upload_list_download_delete_lifecycle(self):
        sample_bytes = b"\x89PNG\r\n\x1a\n" + os.urandom(4096)
        ct, mbody = build_multipart("file", "screenshot.png", "image/png", sample_bytes)

        # Upload as BU member Alice
        st, _, body = http_req(
            f"{self.base_url}/api/v2/storage/tickets/t-acme-1/files",
            method="POST",
            headers={**self.tok_alice, "Content-Type": ct},
            data=mbody,
        )
        self.assertEqual(st, 201, f"Upload failed: {st} {body}")
        meta = json.loads(body)
        for k in ("id", "ticketId", "filename", "mime", "size", "uploadedById", "createdAt"):
            self.assertIn(k, meta)
        self.assertEqual(meta["filename"], "screenshot.png")
        self.assertEqual(meta["mime"], "image/png")
        self.assertEqual(meta["size"], len(sample_bytes))
        self.assertEqual(meta["uploadedById"], "u-alice")
        file_id = meta["id"]

        # Verify backing store has exact bytes
        self.assert_backend_object_exists("t-acme-1", file_id, sample_bytes)

        # List as Alice & Staff
        for tok in (self.tok_alice, self.tok_staff):
            st, _, body = http_req(f"{self.base_url}/api/v2/storage/tickets/t-acme-1/files", headers=tok)
            self.assertEqual(st, 200)
            items = json.loads(body)["items"]
            self.assertEqual(len(items), 1)
            self.assertEqual(items[0]["id"], file_id)

        # Download: cross-tenant Bob -> 404, same-tenant different-BU Carol -> 403, Alice -> 200 exact bytes
        st, _, _ = http_req(f"{self.base_url}/api/v2/storage/files/{file_id}/download", headers=self.tok_bob)
        self.assertEqual(st, 404)
        st, _, _ = http_req(f"{self.base_url}/api/v2/storage/files/{file_id}/download", headers=self.tok_carol)
        self.assertEqual(st, 403)

        st, hdrs, dl_bytes = http_req(f"{self.base_url}/api/v2/storage/files/{file_id}/download", headers=self.tok_alice)
        self.assertEqual(st, 200)
        self.assertEqual(dl_bytes, sample_bytes)
        self.assertIn("image/png", hdrs.get("Content-Type", ""))
        self.assertIn("screenshot.png", hdrs.get("Content-Disposition", ""))

        # Delete: external Alice -> 403, Staff -> 204
        st, _, _ = http_req(f"{self.base_url}/api/v2/storage/files/{file_id}", method="DELETE", headers=self.tok_alice)
        self.assertEqual(st, 403)

        st, _, _ = http_req(f"{self.base_url}/api/v2/storage/files/{file_id}", method="DELETE", headers=self.tok_staff)
        self.assertEqual(st, 204)

        # Post-delete: DB empty, backend object gone, repeat delete -> 404
        st, _, body = http_req(f"{self.base_url}/api/v2/storage/tickets/t-acme-1/files", headers=self.tok_staff)
        self.assertEqual(st, 200)
        self.assertEqual(json.loads(body)["items"], [])
        self.assert_backend_object_missing("t-acme-1", file_id)

        st, _, _ = http_req(f"{self.base_url}/api/v2/storage/files/{file_id}", method="DELETE", headers=self.tok_staff)
        self.assertEqual(st, 404)


class FileBackendStorageTests(StorageContractMixin, unittest.TestCase):
    """Tests storage service against the local `file://` backend (also verifies signed-URL fallback)."""

    @classmethod
    def setUpClass(cls):
        SharedInfra.start()
        SharedInfra.reset_files()
        cls.storage_dir = tempfile.mkdtemp(prefix="spearmint-file-store-")
        os.chmod(cls.storage_dir, 0o700)
        cls.svc_port = free_port()
        cls.svc_cid = subprocess.check_output(
            [
                "podman", "run", "-d", "--rm", "--network", "host",
                "--userns=keep-id:uid=65532,gid=65534",
                "-v", f"{cls.storage_dir}:/var/lib/spearmint-store:rw,Z",
                "-e", f"STORAGE_PORT={cls.svc_port}",
                "-e", f"DATABASE_URL=postgresql://postgres:testpass@127.0.0.1:{SharedInfra.pg_port}/spearmint",
                "-e", "STORAGE_URL=file:///var/lib/spearmint-store",
                "-e", "STORAGE_REDIRECT_SIGNED_URL=1",
                "-e", f"IAP_AUDIENCE={IAP_AUD}",
                "-e", f"JOSE_IAP_JWKS_URL=http://127.0.0.1:{SharedInfra.mock_port}/jwks.json",
                "-e", "JOSE_ALLOW_INSECURE_HTTP=1",
                "-e", "LLM_FETCH_ALLOW_PRIVATE_NET=1",
                IMAGE,
            ],
            text=True,
        ).strip()
        wait_tcp("127.0.0.1", cls.svc_port)
        cls.base_url = f"http://127.0.0.1:{cls.svc_port}"
        cls.tok_staff = {"x-goog-iap-jwt-assertion": sign_iap_jwt(SharedInfra.pem_path, "staff@barefootcoders.com")}
        cls.tok_alice = {"x-goog-iap-jwt-assertion": sign_iap_jwt(SharedInfra.pem_path, "alice@acme.com")}
        cls.tok_carol = {"x-goog-iap-jwt-assertion": sign_iap_jwt(SharedInfra.pem_path, "carol@acme.com")}
        cls.tok_bob = {"x-goog-iap-jwt-assertion": sign_iap_jwt(SharedInfra.pem_path, "bob@other.com")}
        cls.tok_none = {"x-goog-iap-jwt-assertion": sign_iap_jwt(SharedInfra.pem_path, "unassigned@nowhere.com")}

    @classmethod
    def tearDownClass(cls):
        subprocess.run(["podman", "stop", "-t", "2", cls.svc_cid], check=False, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
        shutil.rmtree(cls.storage_dir, ignore_errors=True)

    def assert_backend_object_exists(self, ticket_id: str, file_id: str, expected: bytes):
        path = os.path.join(self.storage_dir, "tickets", ticket_id, file_id)
        self.assertTrue(os.path.isfile(path), f"Expected file on disk at {path}")
        with open(path, "rb") as f:
            actual = f.read()
        self.assertEqual(actual, expected)

    def assert_backend_object_missing(self, ticket_id: str, file_id: str):
        path = os.path.join(self.storage_dir, "tickets", ticket_id, file_id)
        self.assertFalse(os.path.exists(path), f"Expected file removed from disk at {path}")


class GcsBackendStorageTests(StorageContractMixin, unittest.TestCase):
    """Tests storage service against the `gs://` backend via `fsouza/fake-gcs-server`."""

    @classmethod
    def setUpClass(cls):
        SharedInfra.start()
        SharedInfra.reset_files()
        cls.gcs_port = free_port()
        cls.gcs_cid = subprocess.check_output(
            [
                "podman", "run", "-d", "--rm", "--network", "host",
                GCS_IMAGE, "-scheme", "http", "-port", str(cls.gcs_port),
                "-external-url", f"http://127.0.0.1:{cls.gcs_port}",
            ],
            text=True,
        ).strip()
        wait_tcp("127.0.0.1", cls.gcs_port)
        st, _, body = http_req(
            f"http://127.0.0.1:{cls.gcs_port}/storage/v1/b",
            method="POST",
            headers={"Content-Type": "application/json"},
            data=json.dumps({"name": BUCKET}).encode(),
        )
        assert st in (200, 201), f"Bucket create failed: {st} {body}"

        cls.svc_port = free_port()
        cls.svc_cid = subprocess.check_output(
            [
                "podman", "run", "-d", "--rm", "--network", "host",
                "-e", f"STORAGE_PORT={cls.svc_port}",
                "-e", f"DATABASE_URL=postgresql://postgres:testpass@127.0.0.1:{SharedInfra.pg_port}/spearmint",
                "-e", f"STORAGE_URL=gs://{BUCKET}/uploads",
                "-e", f"STORE_GCS_ENDPOINT=http://127.0.0.1:{cls.gcs_port}",
                "-e", f"GCE_METADATA_HOST=127.0.0.1:{SharedInfra.mock_port}",
                "-e", f"IAP_AUDIENCE={IAP_AUD}",
                "-e", f"JOSE_IAP_JWKS_URL=http://127.0.0.1:{SharedInfra.mock_port}/jwks.json",
                "-e", "JOSE_ALLOW_INSECURE_HTTP=1",
                "-e", "LLM_FETCH_ALLOW_PRIVATE_NET=1",
                IMAGE,
            ],
            text=True,
        ).strip()
        wait_tcp("127.0.0.1", cls.svc_port)
        cls.base_url = f"http://127.0.0.1:{cls.svc_port}"
        cls.tok_staff = {"x-goog-iap-jwt-assertion": sign_iap_jwt(SharedInfra.pem_path, "staff@barefootcoders.com")}
        cls.tok_alice = {"x-goog-iap-jwt-assertion": sign_iap_jwt(SharedInfra.pem_path, "alice@acme.com")}
        cls.tok_carol = {"x-goog-iap-jwt-assertion": sign_iap_jwt(SharedInfra.pem_path, "carol@acme.com")}
        cls.tok_bob = {"x-goog-iap-jwt-assertion": sign_iap_jwt(SharedInfra.pem_path, "bob@other.com")}
        cls.tok_none = {"x-goog-iap-jwt-assertion": sign_iap_jwt(SharedInfra.pem_path, "unassigned@nowhere.com")}

    @classmethod
    def tearDownClass(cls):
        subprocess.run(["podman", "stop", "-t", "2", cls.svc_cid], check=False, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
        subprocess.run(["podman", "stop", "-t", "2", cls.gcs_cid], check=False, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)

    def assert_backend_object_exists(self, ticket_id: str, file_id: str, expected: bytes):
        obj_name = urllib.parse.quote(f"uploads/tickets/{ticket_id}/{file_id}", safe="")
        st, _, gcs_bytes = http_req(f"http://127.0.0.1:{self.gcs_port}/storage/v1/b/{BUCKET}/o/{obj_name}?alt=media")
        self.assertEqual(st, 200)
        self.assertEqual(gcs_bytes, expected)

    def assert_backend_object_missing(self, ticket_id: str, file_id: str):
        obj_name = urllib.parse.quote(f"uploads/tickets/{ticket_id}/{file_id}", safe="")
        st, _, _ = http_req(f"http://127.0.0.1:{self.gcs_port}/storage/v1/b/{BUCKET}/o/{obj_name}?alt=media")
        self.assertEqual(st, 404)


if __name__ == "__main__":
    unittest.main(verbosity=2)

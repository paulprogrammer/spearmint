import assert from "node:assert/strict";
import crypto from "node:crypto";
import { describe, it } from "node:test";
import jwt from "jsonwebtoken";
import { OAuth2Client } from "google-auth-library";
import {
  getIapConfig,
  IAP_ISSUER,
  IapAuthError,
  isIapDomainEmail,
  verifyIapAssertion,
} from "../dist/lib/iap.js";

const TEST_AUDIENCE = "/projects/123456789/global/backendServices/987654321";

function createTestKeyPair() {
  const { privateKey, publicKey } = crypto.generateKeyPairSync("ec", {
    namedCurve: "prime256v1",
    publicKeyEncoding: { type: "spki", format: "pem" },
    privateKeyEncoding: { type: "pkcs8", format: "pem" },
  });
  return { privateKey, publicKey };
}

function createMockIapClient(publicKeys) {
  const realClient = new OAuth2Client();
  return {
    async getIapPublicKeys() {
      return { pubkeys: publicKeys };
    },
    async verifySignedJwtWithCertsAsync(
      token,
      certs,
      requiredAudience,
      issuers,
      maxExpiry
    ) {
      return realClient.verifySignedJwtWithCertsAsync(
        token,
        certs,
        requiredAudience,
        issuers,
        maxExpiry
      );
    },
  };
}

describe("getIapConfig", () => {
  it("defaults to disabled with barefootcoders.com allowlist", () => {
    const cfg = getIapConfig({});
    assert.equal(cfg.enabled, false);
    assert.equal(cfg.audience, "");
    assert.deepEqual(cfg.allowedDomains, ["barefootcoders.com"]);
    assert.equal(cfg.loginUrl, "/api/v1/auth/iap/login");
  });

  it("parses enabled config and normalizes allowed domains", () => {
    const cfg = getIapConfig({
      IAP_ENABLED: "true",
      IAP_AUDIENCE: TEST_AUDIENCE,
      IAP_ALLOWED_DOMAINS: " @BarefootCoders.com , example.org ",
      IAP_LOGIN_URL: "/api/v1/auth/iap/login",
    });
    assert.equal(cfg.enabled, true);
    assert.equal(cfg.audience, TEST_AUDIENCE);
    assert.deepEqual(cfg.allowedDomains, ["barefootcoders.com", "example.org"]);
  });
});

describe("isIapDomainEmail", () => {
  it("matches allowed domains case-insensitively", () => {
    assert.equal(
      isIapDomainEmail("Paul@BarefootCoders.com", ["barefootcoders.com"]),
      true
    );
    assert.equal(
      isIapDomainEmail("customer@gmail.com", ["barefootcoders.com"]),
      false
    );
    assert.equal(
      isIapDomainEmail("spoof@notbarefootcoders.com", ["barefootcoders.com"]),
      false
    );
    assert.equal(isIapDomainEmail("not-an-email", ["barefootcoders.com"]), false);
  });
});

describe("verifyIapAssertion", () => {
  const { privateKey, publicKey } = createTestKeyPair();
  const kid = "test-iap-kid-1";
  const mockClient = createMockIapClient({ [kid]: publicKey });
  const enabledConfig = {
    enabled: true,
    audience: TEST_AUDIENCE,
    allowedDomains: ["barefootcoders.com"],
    loginUrl: "/api/v1/auth/iap/login",
  };

  it("verifies a valid ES256 IAP JWT for @barefootcoders.com", async () => {
    const token = jwt.sign(
      {
        email: "Alice@BarefootCoders.com",
        name: "Alice Engineer",
        sub: "accounts.google.com:11223344",
      },
      privateKey,
      {
        algorithm: "ES256",
        keyid: kid,
        issuer: IAP_ISSUER,
        audience: TEST_AUDIENCE,
        expiresIn: "5m",
      }
    );

    const user = await verifyIapAssertion(token, {
      client: mockClient,
      config: enabledConfig,
    });

    assert.deepEqual(user, {
      email: "alice@barefootcoders.com",
      name: "Alice Engineer",
      sub: "accounts.google.com:11223344",
    });
  });

  it("rejects a valid IAP JWT from an unauthorized domain with 403", async () => {
    const token = jwt.sign(
      {
        email: "outsider@example.com",
        sub: "accounts.google.com:99999",
      },
      privateKey,
      {
        algorithm: "ES256",
        keyid: kid,
        issuer: IAP_ISSUER,
        audience: TEST_AUDIENCE,
        expiresIn: "5m",
      }
    );

    await assert.rejects(
      () =>
        verifyIapAssertion(token, {
          client: mockClient,
          config: enabledConfig,
        }),
      (err) => {
        assert.ok(err instanceof IapAuthError);
        assert.equal(err.statusCode, 403);
        assert.equal(err.code, "domain_not_allowed");
        return true;
      }
    );
  });

  it("rejects an IAP JWT with wrong audience with 401", async () => {
    const token = jwt.sign(
      {
        email: "alice@barefootcoders.com",
        sub: "accounts.google.com:11223344",
      },
      privateKey,
      {
        algorithm: "ES256",
        keyid: kid,
        issuer: IAP_ISSUER,
        audience: "/projects/000000/global/backendServices/wrong",
        expiresIn: "5m",
      }
    );

    await assert.rejects(
      () =>
        verifyIapAssertion(token, {
          client: mockClient,
          config: enabledConfig,
        }),
      (err) => {
        assert.ok(err instanceof IapAuthError);
        assert.equal(err.statusCode, 401);
        assert.equal(err.code, "invalid_assertion");
        return true;
      }
    );
  });

  it("rejects a missing assertion header with 401", async () => {
    await assert.rejects(
      () =>
        verifyIapAssertion(undefined, {
          client: mockClient,
          config: enabledConfig,
        }),
      (err) => {
        assert.ok(err instanceof IapAuthError);
        assert.equal(err.statusCode, 401);
        assert.equal(err.code, "missing_assertion");
        return true;
      }
    );
  });

  it("fails closed with 500 when IAP_ENABLED is true but IAP_AUDIENCE is empty", async () => {
    await assert.rejects(
      () =>
        verifyIapAssertion("any-token", {
          client: mockClient,
          config: { ...enabledConfig, audience: "" },
        }),
      (err) => {
        assert.ok(err instanceof IapAuthError);
        assert.equal(err.statusCode, 500);
        assert.equal(err.code, "iap_misconfigured");
        return true;
      }
    );
  });

  it("rejects with 404 when IAP is disabled", async () => {
    await assert.rejects(
      () =>
        verifyIapAssertion("any-token", {
          client: mockClient,
          config: { ...enabledConfig, enabled: false },
        }),
      (err) => {
        assert.ok(err instanceof IapAuthError);
        assert.equal(err.statusCode, 404);
        assert.equal(err.code, "iap_disabled");
        return true;
      }
    );
  });
});

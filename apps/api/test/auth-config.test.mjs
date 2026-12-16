import assert from "node:assert/strict";
import { describe, it } from "node:test";
import {
  getEnvOidcConfig,
  isLocalLoginEnabled,
  resolveRequestOrigin,
} from "../dist/lib/auth.js";

describe("isLocalLoginEnabled", () => {
  it("defaults to true when unset", () => {
    assert.equal(isLocalLoginEnabled({}), true);
  });

  it("returns false when LOCAL_LOGIN_ENABLED is false or 0", () => {
    assert.equal(isLocalLoginEnabled({ LOCAL_LOGIN_ENABLED: "false" }), false);
    assert.equal(isLocalLoginEnabled({ LOCAL_LOGIN_ENABLED: "0" }), false);
    assert.equal(isLocalLoginEnabled({ LOCAL_LOGIN_ENABLED: "true" }), true);
  });
});

describe("getEnvOidcConfig", () => {
  it("returns null when OIDC_ENABLED is not true", () => {
    assert.equal(getEnvOidcConfig(undefined, {}), null);
  });

  it("throws when OIDC_ENABLED is true without issuer or clientId", () => {
    assert.throws(() =>
      getEnvOidcConfig(undefined, { OIDC_ENABLED: "true" })
    );
  });

  it("resolves dynamic redirectUri from forwarded request headers when auto", () => {
    const fakeReq = {
      protocol: "http",
      headers: {
        "x-forwarded-proto": "https",
        "x-forwarded-host": "tickets.34.111.212.131.nip.io",
      },
    };
    const cfg = getEnvOidcConfig(fakeReq, {
      OIDC_ENABLED: "true",
      OIDC_ISSUER: "https://auth.34.111.212.131.nip.io/application/o/pepperminto/",
      OIDC_CLIENT_ID: "pepperminto",
      OIDC_REDIRECT_URI: "auto",
      OIDC_BUTTON_LABEL: "Sign in with External Account",
    });

    assert.deepEqual(cfg, {
      issuer: "https://auth.34.111.212.131.nip.io/application/o/pepperminto/",
      clientId: "pepperminto",
      redirectUri: "https://tickets.34.111.212.131.nip.io/auth/oidc",
      buttonLabel: "Sign in with External Account",
      source: "env",
    });
  });

  it("resolves origin from request headers cleanly", () => {
    const origin = resolveRequestOrigin({
      protocol: "http",
      headers: {
        "x-forwarded-proto": "https",
        "x-forwarded-host": "tickets.barefootcoders.com",
      },
    });
    assert.equal(origin, "https://tickets.barefootcoders.com");
  });
});

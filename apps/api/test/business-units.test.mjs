import assert from "node:assert/strict";
import { describe, it } from "node:test";
import {
  canUserAccessTicket,
  extractBuSlugsFromGroups,
  getBuGroupPrefix,
  slugifyBu,
} from "../dist/lib/businessUnits.js";

describe("slugifyBu & getBuGroupPrefix", () => {
  it("normalizes slugs safely", () => {
    assert.equal(slugifyBu("Acme Corp / Billing & Ops!"), "acme-corp-billing-ops");
    assert.equal(slugifyBu("  ---Test__123---  "), "test-123");
  });

  it("defaults prefix to bu:", () => {
    assert.equal(getBuGroupPrefix({}), "bu:");
    assert.equal(
      getBuGroupPrefix({ OIDC_BU_GROUP_PREFIX: "Pepperminto-BU:" }),
      "pepperminto-bu:"
    );
  });
});

describe("extractBuSlugsFromGroups", () => {
  it("extracts only allowlisted bu: groups and ignores upstream noise", () => {
    const groups = [
      "barefoot-members",
      "Okta-All-Employees",
      "bu:acme-billing",
      "BU:Acme-Ops",
      "bu:acme-billing",
      "bu:   ",
      123,
    ];
    assert.deepEqual(extractBuSlugsFromGroups(groups, "bu:"), [
      "acme-billing",
      "acme-ops",
    ]);
  });

  it("returns empty array for non-array input", () => {
    assert.deepEqual(extractBuSlugsFromGroups(undefined), []);
    assert.deepEqual(extractBuSlugsFromGroups(null), []);
  });
});

describe("canUserAccessTicket", () => {
  const staff = {
    id: "staff-1",
    email: "paul@barefootcoders.com",
    external_user: false,
    isAdmin: true,
  };
  const alice = {
    id: "ext-1",
    email: "alice@acme.com",
    external_user: true,
    isAdmin: false,
  };

  it("always allows internal staff", () => {
    assert.equal(
      canUserAccessTicket(
        staff,
        { email: "someone@other.com", businessUnitId: "bu-99" },
        []
      ),
      true
    );
  });

  it("denies external users with 0 active BUs even on their own email", () => {
    assert.equal(
      canUserAccessTicket(
        alice,
        { email: "alice@acme.com", businessUnitId: "bu-1" },
        []
      ),
      false
    );
  });

  it("allows BU member to access and comment on teammate tickets in any assigned BU", () => {
    assert.equal(
      canUserAccessTicket(
        alice,
        { email: "bob@acme.com", businessUnitId: "bu-2" },
        ["bu-1", "bu-2"]
      ),
      true
    );
  });

  it("denies external user on tickets in another BU", () => {
    assert.equal(
      canUserAccessTicket(
        alice,
        { email: "bob@acme.com", businessUnitId: "bu-3" },
        ["bu-1", "bu-2"]
      ),
      false
    );
  });
});

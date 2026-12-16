import test from "node:test";
import assert from "node:assert/strict";
import {
  buildLivenessReport,
  buildShallowHealthReport,
  buildReadinessReport,
  buildDeepHealthReport,
} from "../dist/lib/health.js";

test("buildLivenessReport returns ok liveness payload", () => {
  const report = buildLivenessReport(42);
  assert.equal(report.status, "ok");
  assert.equal(report.healthy, true);
  assert.equal(report.check, "liveness");
  assert.equal(report.uptimeSeconds, 42);
  assert.ok(report.timestamp);
});

test("buildShallowHealthReport returns ok shallow payload", () => {
  const report = buildShallowHealthReport(10);
  assert.equal(report.status, "ok");
  assert.equal(report.healthy, true);
  assert.equal(report.check, "shallow");
  assert.equal(report.uptimeSeconds, 10);
});

test("buildReadinessReport returns healthy when DB and storage succeed", async () => {
  const report = await buildReadinessReport({
    pingDatabase: async () => {},
    checkStorage: async () => {},
    uptimeSeconds: () => 100,
  });
  assert.equal(report.status, "ok");
  assert.equal(report.healthy, true);
  assert.equal(report.check, "readiness");
  assert.equal(report.checks.database.status, "ok");
  assert.equal(report.checks.storage.status, "ok");
});

test("buildReadinessReport returns error with explicit message when DB fails", async () => {
  const report = await buildReadinessReport({
    pingDatabase: async () => {
      throw new Error("connection refused");
    },
    checkStorage: async () => {},
    uptimeSeconds: () => 100,
  });
  assert.equal(report.status, "error");
  assert.equal(report.healthy, false);
  assert.equal(report.checks.database.status, "error");
  assert.match(report.checks.database.error, /connection refused/);
  assert.equal(report.checks.storage.status, "ok");
});

test("buildReadinessReport times out stalled DB ping", async () => {
  const report = await buildReadinessReport({
    pingDatabase: () => new Promise(() => {}),
    checkStorage: async () => {},
    timeoutMs: 30,
  });
  assert.equal(report.healthy, false);
  assert.equal(report.checks.database.status, "error");
  assert.match(report.checks.database.error, /timed out/i);
});

test("buildDeepHealthReport checks database, storage, and authConfig", async () => {
  const okReport = await buildDeepHealthReport({
    pingDatabase: async () => {},
    checkStorage: async () => {},
    checkAuthConfig: () => {},
    uptimeSeconds: () => 55,
  });
  assert.equal(okReport.healthy, true);
  assert.equal(okReport.check, "deep");
  assert.equal(okReport.checks.authConfig.status, "ok");

  const failReport = await buildDeepHealthReport({
    pingDatabase: async () => {},
    checkStorage: async () => {},
    checkAuthConfig: () => {
      throw new Error("IAP_AUDIENCE missing");
    },
    uptimeSeconds: () => 55,
  });
  assert.equal(failReport.healthy, false);
  assert.equal(failReport.status, "error");
  assert.equal(failReport.checks.authConfig.status, "error");
  assert.match(failReport.checks.authConfig.error, /IAP_AUDIENCE missing/);
});

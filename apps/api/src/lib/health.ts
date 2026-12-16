import fs from "fs/promises";
import { constants as fsConstants } from "fs";
import path from "path";
import { getEnvOidcConfig } from "./auth";
import { getIapConfig } from "./iap";

export interface HealthCheckDetail {
  status: "ok" | "error";
  latencyMs: number;
  error?: string;
}

export interface HealthReport {
  status: "ok" | "degraded" | "error";
  healthy: boolean;
  check: "liveness" | "readiness" | "shallow" | "deep";
  uptimeSeconds: number;
  timestamp: string;
  checks?: Record<string, HealthCheckDetail>;
}

export interface HealthDependencies {
  pingDatabase: () => Promise<void>;
  checkStorage?: () => Promise<void>;
  checkAuthConfig?: () => void;
  uptimeSeconds?: () => number;
  timeoutMs?: number;
}

const DEFAULT_TIMEOUT_MS = 2500;

async function withTimeout<T>(promise: Promise<T>, timeoutMs: number, label: string): Promise<T> {
  let timer: NodeJS.Timeout | undefined;
  try {
    return await Promise.race([
      promise,
      new Promise<never>((_, reject) => {
        timer = setTimeout(() => {
          reject(new Error(`${label} timed out after ${timeoutMs}ms`));
        }, timeoutMs);
      }),
    ]);
  } finally {
    if (timer) clearTimeout(timer);
  }
}

async function runTimedCheck(
  fn: () => Promise<void> | void,
  timeoutMs: number,
  label: string
): Promise<HealthCheckDetail> {
  const started = Date.now();
  try {
    await withTimeout(Promise.resolve().then(fn), timeoutMs, label);
    return {
      status: "ok",
      latencyMs: Date.now() - started,
    };
  } catch (err: any) {
    return {
      status: "error",
      latencyMs: Date.now() - started,
      error: err?.message || String(err),
    };
  }
}

export async function defaultCheckStorage(): Promise<void> {
  const uploadsDir =
    process.env.UPLOADS_DIR?.trim() || path.join(process.cwd(), "uploads");
  await fs.mkdir(uploadsDir, { recursive: true });
  await fs.access(uploadsDir, fsConstants.R_OK | fsConstants.W_OK);
}

export function defaultCheckAuthConfig(): void {
  const iap = getIapConfig();
  if (iap.enabled && !iap.audience) {
    throw new Error("IAP_ENABLED is true but IAP_AUDIENCE is empty");
  }
  // Validates OIDC_ISSUER and OIDC_CLIENT_ID when OIDC_ENABLED=true
  getEnvOidcConfig();
}

export function buildLivenessReport(
  uptimeSeconds: number = Math.floor(process.uptime())
): HealthReport {
  return {
    status: "ok",
    healthy: true,
    check: "liveness",
    uptimeSeconds,
    timestamp: new Date().toISOString(),
  };
}

export function buildShallowHealthReport(
  uptimeSeconds: number = Math.floor(process.uptime())
): HealthReport {
  return {
    status: "ok",
    healthy: true,
    check: "shallow",
    uptimeSeconds,
    timestamp: new Date().toISOString(),
  };
}

export async function buildReadinessReport(
  deps: HealthDependencies
): Promise<HealthReport> {
  const timeoutMs = deps.timeoutMs ?? DEFAULT_TIMEOUT_MS;
  const storageCheck = deps.checkStorage ?? defaultCheckStorage;
  const uptimeSeconds = deps.uptimeSeconds
    ? deps.uptimeSeconds()
    : Math.floor(process.uptime());

  const [database, storage] = await Promise.all([
    runTimedCheck(deps.pingDatabase, timeoutMs, "database"),
    runTimedCheck(storageCheck, timeoutMs, "storage"),
  ]);

  const checks = { database, storage };
  const healthy = Object.values(checks).every((c) => c.status === "ok");

  return {
    status: healthy ? "ok" : "error",
    healthy,
    check: "readiness",
    uptimeSeconds,
    timestamp: new Date().toISOString(),
    checks,
  };
}

export async function buildDeepHealthReport(
  deps: HealthDependencies
): Promise<HealthReport> {
  const timeoutMs = deps.timeoutMs ?? DEFAULT_TIMEOUT_MS;
  const storageCheck = deps.checkStorage ?? defaultCheckStorage;
  const authCheck = deps.checkAuthConfig ?? defaultCheckAuthConfig;
  const uptimeSeconds = deps.uptimeSeconds
    ? deps.uptimeSeconds()
    : Math.floor(process.uptime());

  const [database, storage, authConfig] = await Promise.all([
    runTimedCheck(deps.pingDatabase, timeoutMs, "database"),
    runTimedCheck(storageCheck, timeoutMs, "storage"),
    runTimedCheck(authCheck, timeoutMs, "authConfig"),
  ]);

  const checks = { database, storage, authConfig };
  const healthy = Object.values(checks).every((c) => c.status === "ok");

  return {
    status: healthy ? "ok" : "error",
    healthy,
    check: "deep",
    uptimeSeconds,
    timestamp: new Date().toISOString(),
    checks,
  };
}

import { OAuth2Client } from "google-auth-library";

export const IAP_ISSUER = "https://cloud.google.com/iap";
export const IAP_ASSERTION_HEADER = "x-goog-iap-jwt-assertion";
const PUBLIC_KEYS_TTL_MS = 60 * 60 * 1000; // 1 hour

export type IapErrorCode =
  | "iap_disabled"
  | "iap_misconfigured"
  | "missing_assertion"
  | "invalid_assertion"
  | "domain_not_allowed";

export class IapAuthError extends Error {
  public readonly statusCode: number;
  public readonly code: IapErrorCode;

  constructor(message: string, statusCode: number, code: IapErrorCode) {
    super(message);
    this.name = "IapAuthError";
    this.statusCode = statusCode;
    this.code = code;
  }
}

export interface IapConfig {
  enabled: boolean;
  audience: string;
  allowedDomains: string[];
  loginUrl: string;
}

export interface VerifiedIapUser {
  email: string;
  name: string;
  sub: string;
}

export interface IapPublicKeysClient {
  getIapPublicKeys(): Promise<{ pubkeys: { [key: string]: string } }>;
  verifySignedJwtWithCertsAsync(
    jwt: string,
    certs: { [key: string]: string },
    requiredAudience?: string | string[],
    issuers?: string[],
    maxExpiry?: number
  ): Promise<{ getPayload(): Record<string, any> | undefined }>;
}

const defaultOAuth2Client = new OAuth2Client();

let cachedPublicKeys: { [key: string]: string } | null = null;
let cachedPublicKeysExpiresAt = 0;

export function clearIapKeyCache(): void {
  cachedPublicKeys = null;
  cachedPublicKeysExpiresAt = 0;
}

export function getIapConfig(env: NodeJS.ProcessEnv = process.env): IapConfig {
  const enabled = String(env.IAP_ENABLED || "").trim().toLowerCase() === "true";
  const audience = String(env.IAP_AUDIENCE || "").trim();
  const rawDomains = String(env.IAP_ALLOWED_DOMAINS || "barefootcoders.com");
  const allowedDomains = rawDomains
    .split(",")
    .map((d) => d.trim().toLowerCase().replace(/^@/, ""))
    .filter(Boolean);
  const loginUrl =
    String(env.IAP_LOGIN_URL || "/api/v1/auth/iap/login").trim() ||
    "/api/v1/auth/iap/login";

  return {
    enabled,
    audience,
    allowedDomains,
    loginUrl,
  };
}

export function isIapDomainEmail(
  email: string,
  allowedDomains?: string[]
): boolean {
  const normalized = String(email || "").trim().toLowerCase();
  const atIndex = normalized.lastIndexOf("@");
  if (atIndex <= 0 || atIndex === normalized.length - 1) {
    return false;
  }
  const domain = normalized.slice(atIndex + 1);
  const domains = allowedDomains ?? getIapConfig().allowedDomains;
  return domains.includes(domain);
}

async function getCachedIapPublicKeys(
  client: IapPublicKeysClient,
  forceRefresh = false
): Promise<{ [key: string]: string }> {
  const now = Date.now();
  if (!forceRefresh && cachedPublicKeys && now < cachedPublicKeysExpiresAt) {
    return cachedPublicKeys;
  }

  const response = await client.getIapPublicKeys();
  cachedPublicKeys = response.pubkeys;
  cachedPublicKeysExpiresAt = now + PUBLIC_KEYS_TTL_MS;
  return cachedPublicKeys;
}

export async function verifyIapAssertion(
  assertionJwt: string | string[] | undefined,
  options?: {
    client?: IapPublicKeysClient;
    config?: IapConfig;
  }
): Promise<VerifiedIapUser> {
  const config = options?.config ?? getIapConfig();

  if (!config.enabled) {
    throw new IapAuthError("IAP SSO is not enabled", 404, "iap_disabled");
  }

  if (!config.audience) {
    throw new IapAuthError(
      "IAP_AUDIENCE must be configured when IAP_ENABLED is true",
      500,
      "iap_misconfigured"
    );
  }

  if (config.allowedDomains.length === 0) {
    throw new IapAuthError(
      "IAP_ALLOWED_DOMAINS must include at least one domain",
      500,
      "iap_misconfigured"
    );
  }

  const token = Array.isArray(assertionJwt) ? assertionJwt[0] : assertionJwt;
  if (!token || typeof token !== "string" || token.trim().length === 0) {
    throw new IapAuthError(
      "Missing X-Goog-IAP-JWT-Assertion header",
      401,
      "missing_assertion"
    );
  }

  const client: IapPublicKeysClient = options?.client ?? defaultOAuth2Client;
  const useCache = !options?.client;

  let ticket: { getPayload(): Record<string, any> | undefined };
  try {
    const pubkeys = useCache
      ? await getCachedIapPublicKeys(client, false)
      : (await client.getIapPublicKeys()).pubkeys;

    try {
      ticket = await client.verifySignedJwtWithCertsAsync(
        token.trim(),
        pubkeys,
        config.audience,
        [IAP_ISSUER]
      );
    } catch (firstErr) {
      if (!useCache) {
        throw firstErr;
      }
      // Retry once with freshly fetched keys in case Google rotated IAP signing keys
      const refreshedKeys = await getCachedIapPublicKeys(client, true);
      ticket = await client.verifySignedJwtWithCertsAsync(
        token.trim(),
        refreshedKeys,
        config.audience,
        [IAP_ISSUER]
      );
    }
  } catch (err: any) {
    throw new IapAuthError(
      `Invalid IAP JWT assertion: ${err?.message || "verification failed"}`,
      401,
      "invalid_assertion"
    );
  }

  const payload = ticket.getPayload();
  const rawEmail = typeof payload?.email === "string" ? payload.email : "";
  const email = rawEmail.trim().toLowerCase();

  if (!email) {
    throw new IapAuthError(
      "IAP JWT assertion is missing an email claim",
      401,
      "invalid_assertion"
    );
  }

  if (!isIapDomainEmail(email, config.allowedDomains)) {
    throw new IapAuthError(
      `Email domain for ${email} is not authorized for IAP SSO`,
      403,
      "domain_not_allowed"
    );
  }

  const rawName = typeof payload?.name === "string" ? payload.name.trim() : "";
  const name = rawName.length > 0 ? rawName : email.split("@")[0] || "Staff User";
  const sub = typeof payload?.sub === "string" ? payload.sub : email;

  return {
    email,
    name,
    sub,
  };
}

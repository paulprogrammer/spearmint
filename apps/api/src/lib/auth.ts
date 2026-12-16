// functions for easily finding relevant auth methods

import { FastifyRequest } from "fastify";
import { prisma } from "../prisma";

export interface OidcRuntimeConfig {
  issuer: string;
  clientId: string;
  redirectUri: string;
  buttonLabel: string;
  source: "env" | "db";
}

export function isLocalLoginEnabled(
  env: NodeJS.ProcessEnv = process.env
): boolean {
  const raw = String(env.LOCAL_LOGIN_ENABLED ?? "true")
    .trim()
    .toLowerCase();
  return raw !== "false" && raw !== "0";
}

export function resolveRequestOrigin(request?: FastifyRequest): string | null {
  if (!request) return null;
  const protoHeader = String(request.headers["x-forwarded-proto"] || "")
    .split(",")[0]
    .trim();
  const hostHeader = String(
    request.headers["x-forwarded-host"] || request.headers.host || ""
  )
    .split(",")[0]
    .trim();
  if (!hostHeader) return null;
  const protocol = protoHeader || request.protocol || "https";
  return `${protocol}://${hostHeader}`;
}

export function getEnvOidcConfig(
  request?: FastifyRequest,
  env: NodeJS.ProcessEnv = process.env
): OidcRuntimeConfig | null {
  const enabled =
    String(env.OIDC_ENABLED || "")
      .trim()
      .toLowerCase() === "true";
  if (!enabled) return null;

  const issuer = String(env.OIDC_ISSUER || "").trim();
  const clientId = String(env.OIDC_CLIENT_ID || "").trim();
  if (!issuer || !clientId) {
    throw new Error(
      "OIDC_ISSUER and OIDC_CLIENT_ID must be configured when OIDC_ENABLED is true"
    );
  }

  const configuredRedirect = String(env.OIDC_REDIRECT_URI || "").trim();
  let redirectUri = configuredRedirect;
  if (!redirectUri || redirectUri.toLowerCase() === "auto") {
    const origin =
      resolveRequestOrigin(request) ||
      String(env.DASHBOARD_URL || env.BASE_URL || "").replace(/\/$/, "");
    if (!origin) {
      throw new Error(
        "Unable to determine OIDC redirect URI; set OIDC_REDIRECT_URI or DASHBOARD_URL"
      );
    }
    redirectUri = `${origin}/auth/oidc`;
  }

  const buttonLabel =
    String(env.OIDC_BUTTON_LABEL || "Sign in with External Account").trim() ||
    "Sign in with External Account";

  return {
    issuer,
    clientId,
    redirectUri,
    buttonLabel,
    source: "env",
  };
}

export async function getOidcConfig(
  request?: FastifyRequest
): Promise<OidcRuntimeConfig> {
  const envConfig = getEnvOidcConfig(request);
  if (envConfig) {
    return envConfig;
  }

  const config = await prisma.openIdConfig.findFirst();
  if (!config) {
    throw new Error("Config not found in the database");
  }
  return {
    issuer: config.issuer,
    clientId: config.clientId,
    redirectUri: config.redirectUri,
    buttonLabel: "Sign in with OIDC",
    source: "db",
  };
}

export async function getOAuthProvider() {
  const provider = await prisma.oAuthProvider.findFirst();
  if (!provider) {
    throw new Error(`OAuth provider ${provider} not found`);
  }
  return provider;
}

export async function getSAMLProvider(providerName: any) {
  const provider = await prisma.sAMLProvider.findUnique({
    where: { name: providerName },
  });
  if (!provider) {
    throw new Error(`SAML provider ${providerName} not found`);
  }
  return provider;
}

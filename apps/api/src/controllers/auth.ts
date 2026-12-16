import axios from "axios";
import bcrypt from "bcrypt";
import crypto from "crypto";
import { FastifyInstance, FastifyReply, FastifyRequest } from "fastify";
import jwt from "jsonwebtoken";
import { LRUCache } from "lru-cache";
import * as oidcClient from "openid-client";
import { AuthorizationCode } from "simple-oauth2";
import {
  getEnvOidcConfig,
  getOAuthProvider,
  getOidcConfig,
  isLocalLoginEnabled,
} from "../lib/auth";
import {
  extractBuSlugsFromGroups,
  findActiveBusinessUnitsBySlugs,
  getUserActiveBusinessUnits,
  getUserManualActiveBusinessUnitCount,
  NO_BUSINESS_UNIT_MESSAGE,
  syncUserBusinessUnitsFromOidc,
} from "../lib/businessUnits";
import { track } from "../lib/hog";
import {
  getIapConfig,
  IAP_ASSERTION_HEADER,
  IapAuthError,
  isIapDomainEmail,
  verifyIapAssertion,
} from "../lib/iap";
import { forgotPassword } from "../lib/nodemailer/auth/forgot-password";
import { requirePermission } from "../lib/roles";
import { checkSession, createUserSession } from "../lib/session";
import { getOAuthClient } from "../lib/utils/oauth_client";
import { getOidcClient } from "../lib/utils/oidc_client";
import { prisma } from "../prisma";

const options = {
  max: 500, // Maximum number of items in cache
  ttl: 1000 * 60 * 5, // Items expire after 5 minutes
};

const cache = new LRUCache(options);

async function getUserEmails(token: string) {
  const res = await axios.get("https://api.github.com/user/emails", {
    headers: {
      Authorization: `token ${token}`,
    },
  });

  // Return only the primary email address
  const primaryEmail = res.data.find(
    (email: { primary: boolean }) => email.primary
  );
  return primaryEmail ? primaryEmail.email : null; // Return the email or null if not found
}

function generateRandomPassword(length: number): string {
  const charset =
    "abcdefghijklmnopqrstuvwxyzABCDEFGHIJKLMNOPQRSTUVWXYZ0123456789!@#$%^&*()_+";
  let password = "";
  for (let i = 0; i < length; i++) {
    const randomIndex = Math.floor(Math.random() * charset.length);
    password += charset[randomIndex];
  }
  return password;
}

async function tracking(event: string, properties: any) {
  const client = track();

  client.capture({
    event: event,
    properties: properties,
    distinctId: "uuid",
  });
}

function buildSessionCookie(token: string, request: FastifyRequest): string {
  const forwardedProto = String(request.headers["x-forwarded-proto"] || "")
    .split(",")[0]
    .trim()
    .toLowerCase();
  const isSecure =
    forwardedProto === "https" ||
    request.protocol === "https" ||
    process.env.NODE_ENV === "production";

  const parts = [
    `session=${encodeURIComponent(token)}`,
    "Path=/",
    `Max-Age=${8 * 60 * 60}`,
    "SameSite=Lax",
  ];
  if (isSecure) {
    parts.push("Secure");
  }
  return parts.join("; ");
}

function serializeAuthUser(user: any) {
  return {
    id: user.id,
    email: user.email,
    name: user.name,
    isAdmin: user.isAdmin,
    language: user.language,
    ticket_created: user.notify_ticket_created,
    ticket_status_changed: user.notify_ticket_status_changed,
    ticket_comments: user.notify_ticket_comments,
    ticket_assigned: user.notify_ticket_assigned,
    firstLogin: user.firstLogin,
    external_user: user.external_user,
  };
}

async function provisionOrLoadIapUser(email: string, name: string) {
  const normalizedEmail = email.trim().toLowerCase();
  const existing = await prisma.user.findUnique({
    where: { email: normalizedEmail },
  });

  const user = await prisma.user.upsert({
    where: { email: normalizedEmail },
    update: {},
    create: {
      email: normalizedEmail,
      password: null,
      name: name || normalizedEmail.split("@")[0] || "Staff User",
      isAdmin: true,
      language: "en",
      external_user: false,
      firstLogin: true,
    },
  });

  return { user, isNewUser: !existing };
}

export function authRoutes(fastify: FastifyInstance) {
  // Register a new user
  fastify.post(
    "/api/v1/auth/user/register",
    {
      schema: {
        body: {
          type: "object",
          properties: {
            email: { type: "string" },
            password: { type: "string" },
            admin: { type: "boolean" },
            name: { type: "string" },
          },
          required: ["email", "password", "name", "admin"],
        },
        response: {
          200: {
            type: "object",
            properties: {
              success: { type: "boolean" },
            },
            additionalProperties: true,
          },
        },
      },
    },
    async (request: FastifyRequest, reply: FastifyReply) => {
      let { email, password, admin, name } = request.body as {
        email: string;
        password: string;
        admin: boolean;
        name: string;
      };

      const requester = await checkSession(request);

      if (!requester?.isAdmin) {
        return reply.code(401).send({
          message: "Unauthorized",
        });
      }

      // Checks if email already exists
      let record = await prisma.user.findUnique({
        where: { email },
      });

      // if exists, return 400
      if (record) {
        return reply.code(400).send({
          message: "Email already exists",
        });
      }

      const user = await prisma.user.create({
        data: {
          email,
          password: await bcrypt.hash(password, 10),
          name,
          isAdmin: admin,
        },
      });

      const hog = track();

      hog.capture({
        event: "user_registered",
        distinctId: user.id,
      });

      reply.send({
        success: true,
      });
    }
  );

  // Register a new external user
  fastify.post(
    "/api/v1/auth/user/register/external",
    {
      schema: {
        body: {
          type: "object",
          properties: {
            email: { type: "string" },
            password: { type: "string" },
            name: { type: "string" },
            language: { type: "string" },
          },
          required: ["email", "password", "name"],
        },
        response: {
          200: {
            type: "object",
            properties: {
              success: { type: "boolean" },
            },
            additionalProperties: true,
          },
        },
      },
    },
    async (request: FastifyRequest, reply: FastifyReply) => {
      if (!isLocalLoginEnabled()) {
        return reply.code(403).send({
          success: false,
          message:
            "Self-registration is disabled. External users must be aligned to an authorized Business Unit and sign in via SSO.",
        });
      }

      let { email, password, name, language } = request.body as {
        email: string;
        password: string;
        name: string;
        language: string;
      };
      const normalizedEmail = String(email || "").trim().toLowerCase();
      const iapConfig = getIapConfig();
      if (
        iapConfig.enabled &&
        isIapDomainEmail(normalizedEmail, iapConfig.allowedDomains)
      ) {
        return reply.code(403).send({
          success: false,
          message:
            "Barefoot Coders accounts must sign in using Barefoot Coders SSO.",
        });
      }
      const normalizedNameRaw = typeof name === "string" ? name.trim() : "";
      const fallbackName =
        normalizedEmail && normalizedEmail.includes("@")
          ? normalizedEmail.split("@")[0]
          : "Customer";
      const normalizedName = normalizedNameRaw.length > 0 ? normalizedNameRaw : fallbackName;

      // Checks if email already exists
      let record = await prisma.user.findUnique({
        where: { email: normalizedEmail },
      });

      // if exists, return 400
      if (record) {
        return reply.code(400).send({
          message: "Email already exists",
        });
      }

      const user = await prisma.user.create({
        data: {
          email: normalizedEmail,
          password: await bcrypt.hash(password, 10),
          name: normalizedName,
          isAdmin: false,
          language,
          external_user: true,
          firstLogin: false,
        },
      });

      const hog = track();

      hog.capture({
        event: "user_registered_external",
        distinctId: user.id,
      });

      reply.send({
        success: true,
      });
    }
  );

  // Forgot password & generate code
  fastify.post(
    "/api/v1/auth/password-reset",
    {
      schema: {
        body: {
          type: "object",
          properties: {
            email: { type: "string" },
            link: { type: "string" },
          },
        },
        response: {
          200: {
            type: "object",
            properties: {
              success: { type: "boolean" },
              message: { type: "string" },
            },
            additionalProperties: true,
          },
        },
      },
    },
    async (request: FastifyRequest, reply: FastifyReply) => {
      const { email, link } = request.body as { email: string; link: string };

      let user = await prisma.user.findUnique({
        where: { email },
      });

      if (!user) {
        return reply.code(401).send({
          message: "Invalid email",
          success: false,
        });
      }

      function generateRandomCode(length = 6) {
        const min = Math.pow(10, length - 1); // Minimum number for the given length
        const max = Math.pow(10, length) - 1; // Maximum number for the given length
        return Math.floor(Math.random() * (max - min + 1)) + min;
      }

      const code = generateRandomCode();

      const uuid = await prisma.passwordResetToken.create({
        data: {
          userId: user!.id,
          code: String(code),
        },
      });

      forgotPassword(email, String(code), link, uuid.id);

      reply.send({
        success: true,
      });
    }
  );

  // Check code & uuid us valid
  fastify.post(
    "/api/v1/auth/password-reset/code",
    {
      schema: {
        body: {
          type: "object",
          properties: {
            code: { type: "string" },
            uuid: { type: "string" },
          },
        },
        response: {
          200: {
            type: "object",
            properties: {
              success: { type: "boolean" },
              message: { type: "string" },
            },
            additionalProperties: true,
          },
        },
      },
    },
    async (request: FastifyRequest, reply: FastifyReply) => {
      const { code, uuid } = request.body as { code: string; uuid: string };

      const reset = await prisma.passwordResetToken.findUnique({
        where: { code: code, id: uuid },
      });

      if (!reset) {
        reply.code(401).send({
          message: "Invalid Code",
          success: false,
        });
      } else {
        reply.send({
          success: true,
        });
      }
    }
  );

  // Reset users password via code
  fastify.post(
    "/api/v1/auth/password-reset/password",
    {
      schema: {
        body: {
          type: "object",
          properties: {
            password: { type: "string" },
            code: { type: "string" },
          },
        },
        response: {
          200: {
            type: "object",
            properties: {
              success: { type: "boolean" },
              message: { type: "string" },
            },
            additionalProperties: true,
          },
        },
      },
    },
    async (request: FastifyRequest, reply: FastifyReply) => {
      const { password, code } = request.body as {
        password: string;
        code: string;
      };

      const user = await prisma.passwordResetToken.findUnique({
        where: { code: code },
      });

      if (!user) {
        return reply.code(401).send({
          message: "Invalid Code",
          success: false,
        });
      }

      await prisma.user.update({
        where: { id: user!.userId },
        data: {
          password: await bcrypt.hash(password, 10),
        },
      });

      reply.send({
        success: true,
      });
    }
  );

  // User password login route
  fastify.post(
    "/api/v1/auth/login",
    {
      schema: {
        body: {
          properties: {
            email: { type: "string" },
            password: { type: "string" },
          },
          required: ["email", "password"],
        },
        response: {
          200: {
            type: "object",
            properties: {
              token: { type: "string" },
              user: { type: "object", additionalProperties: true },
            },
            additionalProperties: true,
          },
        },
      },
    },
    async (request: FastifyRequest, reply: FastifyReply) => {
      if (!isLocalLoginEnabled()) {
        return reply.code(403).send({
          success: false,
          message: "Local password login is disabled. Please use SSO to sign in.",
        });
      }

      let { email, password } = request.body as {
        email: string;
        password: string;
      };

      const normalizedEmail = String(email || "").trim().toLowerCase();
      const iapConfig = getIapConfig();
      if (
        iapConfig.enabled &&
        isIapDomainEmail(normalizedEmail, iapConfig.allowedDomains)
      ) {
        return reply.code(403).send({
          success: false,
          message:
            "Barefoot Coders accounts must sign in using Barefoot Coders SSO.",
        });
      }

      let user = await prisma.user.findUnique({
        where: { email },
      });

      if (!user?.password) {
        return reply.code(401).send({
          message: "Invalid email or password",
        });
      }

      const isPasswordValid = await bcrypt.compare(password, user!.password);

      if (!isPasswordValid) {
        reply.code(401).send({
          message: "Invalid email or password",
        });
        throw new Error("Password is not valid");
      }

      // Generate a secure session token
      var secret = Buffer.from(process.env.SECRET!, "base64");
      const token = jwt.sign(
        {
          data: {
            id: user!.id,
            // Add a unique identifier for this session
            sessionId: crypto.randomBytes(32).toString("hex"),
          },
        },
        secret,
        {
          expiresIn: "8h",
          algorithm: "HS256",
        }
      );

      // Store session with additional security info
      await prisma.session.create({
        data: {
          userId: user!.id,
          sessionToken: token,
          expires: new Date(Date.now() + 8 * 60 * 60 * 1000), // 8 hours
          userAgent: request.headers["user-agent"] || "",
          ipAddress: request.ip,
        },
      });

      await tracking("user_logged_in_password", {});

      const data = {
        id: user!.id,
        email: user!.email,
        name: user!.name,
        isAdmin: user!.isAdmin,
        language: user!.language,
        ticket_created: user!.notify_ticket_created,
        ticket_status_changed: user!.notify_ticket_status_changed,
        ticket_comments: user!.notify_ticket_comments,
        ticket_assigned: user!.notify_ticket_assigned,
        firstLogin: user!.firstLogin,
        external_user: user!.external_user,
      };

      reply.send({
        token,
        user: data,
      });
    }
  );

  // Checks if a user is password auth or other
  fastify.get(
    "/api/v1/auth/check",
    {
      schema: {
        response: {
          200: {
            type: "object",
            properties: {
              success: { type: "boolean" },
              message: { type: "string" },
              oauth: { type: "boolean" },
              type: { type: "string" },
              url: { type: "string" },
            },
            additionalProperties: true,
          },
        },
      },
    },
    async (request: FastifyRequest, reply: FastifyReply) => {
      const iapConfig = getIapConfig();
      const localLoginEnabled = isLocalLoginEnabled();
      const iapMeta = {
        enabled: iapConfig.enabled,
        loginUrl: iapConfig.loginUrl,
        assertionPresent: Boolean(
          iapConfig.enabled && request.headers[IAP_ASSERTION_HEADER]
        ),
      };

      const envOidcConfig = getEnvOidcConfig(request);
      if (envOidcConfig) {
        const oidcConfig = await getOidcClient(envOidcConfig);
        const codeVerifier = oidcClient.randomPKCECodeVerifier();
        const codeChallenge =
          await oidcClient.calculatePKCECodeChallenge(codeVerifier);
        const state = oidcClient.randomState();

        cache.set(state, {
          codeVerifier,
          redirectUri: envOidcConfig.redirectUri,
        });

        const url = oidcClient.buildAuthorizationUrl(oidcConfig, {
          scope: "openid email profile",
          response_type: "code",
          redirect_uri: envOidcConfig.redirectUri,
          code_challenge: codeChallenge,
          code_challenge_method: "S256",
          state,
        });

        return reply.send({
          type: "oidc",
          success: true,
          url: url.toString(),
          oidcLabel: envOidcConfig.buttonLabel,
          localLoginEnabled,
          iap: iapMeta,
        });
      }

      const authtype = await prisma.config.findMany({
        where: {
          sso_active: true,
        },
      });

      if (authtype.length === 0) {
        return reply.code(200).send({
          success: true,
          message: "SSO not enabled",
          oauth: false,
          localLoginEnabled,
          iap: iapMeta,
        });
      }

      const provider = authtype[0].sso_provider;
      const sso_active = authtype[0].sso_active;

      if (!sso_active) {
        return reply.code(200).send({
          success: true,
          message: "SSO not enabled",
          oauth: false,
          localLoginEnabled,
          iap: iapMeta,
        });
      }

      // Find out which config type it is, then action accordinly
      switch (provider) {
        case "oidc":
          const config = await getOidcConfig(request);
          if (!config) {
            return reply
              .code(500)
              .send({ error: "OIDC configuration not found" });
          }

          const oidcConfig = await getOidcClient(config);

          const codeVerifier = oidcClient.randomPKCECodeVerifier();
          const codeChallenge =
            await oidcClient.calculatePKCECodeChallenge(codeVerifier);
          const state = oidcClient.randomState();

          cache.set(state, {
            codeVerifier: codeVerifier,
            redirectUri: config.redirectUri,
          });

          const url = oidcClient.buildAuthorizationUrl(oidcConfig, {
            scope: "openid email profile",
            response_type: "code",
            redirect_uri: config.redirectUri,
            code_challenge: codeChallenge,
            code_challenge_method: "S256",
            state: state,
          });

          reply.send({
            type: "oidc",
            success: true,
            url: url.toString(),
            oidcLabel: config.buttonLabel,
            localLoginEnabled,
            iap: iapMeta,
          });

          break;
        case "oauth":
          const oauthProvider = await getOAuthProvider();

          if (!oauthProvider) {
            return reply.code(500).send({
              error: `OAuth provider ${provider} configuration not found`,
            });
          }

          const client = getOAuthClient({
            ...oauthProvider,
            name: oauthProvider.name,
          });

          // Generate authorization URL
          const uri = client.authorizeURL({
            redirect_uri: oauthProvider.redirectUri,
            scope: oauthProvider.scope,
          });

          reply.send({
            type: "oauth",
            success: true,
            url: uri,
            localLoginEnabled,
            iap: iapMeta,
          });

          break;
        default:
          reply.send({
            success: true,
            oauth: false,
            localLoginEnabled,
            iap: iapMeta,
          });
          break;
      }
    }
  );

  // Google Cloud IAP SSO browser redirect login route
  fastify.get(
    "/api/v1/auth/iap/login",
    {
      schema: {
        description:
          "Authenticates a staff user via a Google Cloud IAP JWT assertion, mints a Pepperminto session cookie, and redirects into the app.",
        response: {
          302: {
            type: "null",
          },
        },
      },
    },
    async (request: FastifyRequest, reply: FastifyReply) => {
      const accept = String(request.headers.accept || "");
      const wantsHtml = accept.includes("text/html");

      try {
        const verified = await verifyIapAssertion(
          request.headers[IAP_ASSERTION_HEADER]
        );
        const { user, isNewUser } = await provisionOrLoadIapUser(
          verified.email,
          verified.name
        );

        await tracking(
          isNewUser ? "user_created_iap" : "user_logged_in_iap",
          {}
        );

        const { token } = await createUserSession(user.id, request);
        reply.header("Set-Cookie", buildSessionCookie(token, request));
        return reply.redirect(user.firstLogin ? "/onboarding" : "/");
      } catch (err: any) {
        const statusCode =
          err instanceof IapAuthError ? err.statusCode : 500;
        const code = err instanceof IapAuthError ? err.code : "iap_failed";
        const message = err?.message || "IAP authentication failed";

        request.log.error({ err, code }, "IAP login failed");

        if (wantsHtml) {
          return reply.redirect(`/auth/login?error=${encodeURIComponent(code)}`);
        }

        return reply.code(statusCode).send({
          success: false,
          code,
          message,
        });
      }
    }
  );

  // Google Cloud IAP SSO JSON session exchange route
  fastify.post(
    "/api/v1/auth/iap/session",
    {
      schema: {
        description:
          "Verifies a Google Cloud IAP JWT assertion header and returns a Pepperminto session token and user profile.",
        response: {
          200: {
            type: "object",
            properties: {
              success: { type: "boolean" },
              token: { type: "string" },
              onboarding: { type: "boolean" },
              user: { type: "object", additionalProperties: true },
            },
            additionalProperties: true,
          },
        },
      },
    },
    async (request: FastifyRequest, reply: FastifyReply) => {
      try {
        const verified = await verifyIapAssertion(
          request.headers[IAP_ASSERTION_HEADER]
        );
        const { user, isNewUser } = await provisionOrLoadIapUser(
          verified.email,
          verified.name
        );

        await tracking(
          isNewUser ? "user_created_iap" : "user_logged_in_iap",
          {}
        );

        const { token } = await createUserSession(user.id, request);
        reply.header("Set-Cookie", buildSessionCookie(token, request));

        return reply.send({
          success: true,
          token,
          onboarding: user.firstLogin,
          user: serializeAuthUser(user),
        });
      } catch (err: any) {
        const statusCode =
          err instanceof IapAuthError ? err.statusCode : 500;
        const code = err instanceof IapAuthError ? err.code : "iap_failed";
        const message = err?.message || "IAP authentication failed";

        request.log.error({ err, code }, "IAP session exchange failed");

        return reply.code(statusCode).send({
          success: false,
          code,
          message,
        });
      }
    }
  );

  // oidc api callback route
  fastify.get(
    "/api/v1/auth/oidc/callback",
    {
      schema: {
        response: {
          200: {
            type: "object",
            properties: {
              token: { type: "string" },
              onboarding: { type: "boolean" },
              success: { type: "boolean" },
            },
            additionalProperties: true,
          },
        },
      },
    },
    async (request: FastifyRequest, reply: FastifyReply) => {
      try {
        const oidc = await getOidcConfig(request);

        const oidcConfig = await getOidcClient(oidc);
        if (!oidcConfig) {
          return reply
            .code(500)
            .send({ error: "OIDC configuration not properly set" });
        }

        const protocol =
          (request.headers["x-forwarded-proto"] as string) ||
          request.protocol ||
          "http";
        const host =
          (request.headers["x-forwarded-host"] as string) ||
          request.headers.host;
        const currentUrl = new URL(request.url, `${protocol}://${host}`);

        const state = currentUrl.searchParams.get("state");
        if (!state) {
          return reply.status(400).send("Missing state");
        }

        const sessionData: any = cache.get(state);

        if (!sessionData) {
          return reply.status(400).send("Invalid or expired session");
        }

        const { codeVerifier, redirectUri: cachedRedirectUri } = sessionData;

        // Handle the case where codeVerifier is not found
        if (!codeVerifier) {
          return reply.status(400).send("Invalid or expired session");
        }

        // openid-client infers redirect_uri from the URL passed to authorizationCodeGrant.
        // currentUrl is the API callback URL, but the IdP has the client-facing
        // redirectUri registered. We must pass a URL with that path but keep the
        // code/state query params so the token exchange succeeds.
        const redirectUrl = new URL(cachedRedirectUri || oidc.redirectUri);
        redirectUrl.search = currentUrl.search;

        let tokens = await oidcClient.authorizationCodeGrant(
          oidcConfig,
          redirectUrl,
          {
            pkceCodeVerifier: codeVerifier,
            expectedState: state,
          }
        );

        // Clean up: Remove the codeVerifier from the cache
        cache.delete(state);

        if (!tokens.access_token) {
          return reply.status(400).send("Missing access token");
        }

        // Retrieve user information — validate subject if claims are available
        const claims = tokens.claims();
        const userInfo = await oidcClient.fetchUserInfo(
          oidcConfig,
          tokens.access_token,
          claims?.sub ?? oidcClient.skipSubjectCheck
        );

        const rawEmail =
          typeof userInfo.email === "string" ? userInfo.email : "";
        const userEmail = rawEmail.trim().toLowerCase();
        if (!userEmail) {
          return reply.status(400).send({
            success: false,
            error: "OIDC user info missing email",
          });
        }

        const iapConfig = getIapConfig();
        if (
          iapConfig.enabled &&
          isIapDomainEmail(userEmail, iapConfig.allowedDomains)
        ) {
          return reply.status(403).send({
            success: false,
            code: "use_iap_sso",
            error:
              "Barefoot Coders accounts must sign in using Barefoot Coders SSO.",
          });
        }

        const displayName =
          (typeof userInfo.name === "string" && userInfo.name.trim()) ||
          userEmail.split("@")[0] ||
          "Customer";

        // Resolve allowlisted Business Units from Authentik OIDC groups claim
        const rawGroups = Array.isArray((userInfo as any).groups)
          ? (userInfo as any).groups
          : Array.isArray((claims as any)?.groups)
          ? (claims as any).groups
          : [];
        const candidateSlugs = extractBuSlugsFromGroups(rawGroups);
        const matchedOidcBUs =
          await findActiveBusinessUnitsBySlugs(candidateSlugs);

        // Check whether this user already exists with any active manual BU alignment
        const existingUser = await prisma.user.findUnique({
          where: { email: userEmail },
        });
        const existingManualBuCount = existingUser
          ? await getUserManualActiveBusinessUnitCount(existingUser.id)
          : 0;

        // Fail closed: refuse to create or admit an unmapped external user (0 active BUs)
        if (matchedOidcBUs.length === 0 && existingManualBuCount === 0) {
          return reply.status(403).send({
            success: false,
            code: "no_business_unit",
            error: NO_BUSINESS_UNIT_MESSAGE,
          });
        }

        const isNewUser = !existingUser;

        const user = await prisma.user.upsert({
          where: { email: userEmail },
          update: {}, // existing users: no changes on login
          create: {
            email: userEmail,
            password: null,
            name: displayName,
            isAdmin: false,
            language: "en",
            external_user: true,
            firstLogin: false,
          },
        });

        // Reconcile federated OIDC Business Unit memberships (preserving manual assignments)
        await syncUserBusinessUnitsFromOidc(
          user.id,
          matchedOidcBUs.map((bu) => bu.id)
        );

        await tracking(
          isNewUser ? "user_created_oidc" : "user_logged_in_oidc",
          {}
        );

        const { token: signed_token } = await createUserSession(
          user.id,
          request
        );

        // Send Response
        reply.send({
          token: signed_token,
          onboarding: user.firstLogin,
          external_user: user.external_user,
          success: true,
        });
      } catch (error: any) {
        console.error("Authentication error:", error);
        reply.status(403).send({
          success: false,
          error: "OIDC callback error",
          details: error.message,
        });
      }
    }
  );

  // oauth api callback route
  fastify.get(
    "/api/v1/auth/oauth/callback",
    {
      schema: {
        querystring: {
          type: "object",
          properties: {
            code: { type: "string" },
          },
          required: ["code"],
        },
        response: {
          200: {
            type: "object",
            properties: {
              token: { type: "string" },
              onboarding: { type: "boolean" },
              success: { type: "boolean" },
              message: { type: "string" },
            },
            additionalProperties: true,
          },
        },
      },
    },
    async (request: FastifyRequest, reply: FastifyReply) => {
      const { code }: any = request.query;
      const oauthProvider = await getOAuthProvider();

      if (!oauthProvider) {
        return reply.code(500).send({
          error: `OAuth provider configuration not found`,
        });
      }

      const client = new AuthorizationCode({
        client: {
          id: oauthProvider.clientId,
          secret: oauthProvider.clientSecret,
        },
        auth: {
          tokenHost: oauthProvider.authorizationUrl,
        },
      });

      const tokenParams = {
        code,
        redirect_uri: oauthProvider.redirectUri,
      };

      try {
        // Exchange authorization code for an access token
        const fetch_token = await client.getToken(tokenParams);
        const access_token = fetch_token.token.access_token;

        // // Fetch user info from the provider
        const userInfoResponse: any = await axios.get(
          oauthProvider.userInfoUrl,
          {
            headers: {
              Authorization: `Bearer ${access_token}`,
            },
          }
        );

        const emails =
          oauthProvider.name === "github"
            ? await getUserEmails(access_token as string)
            : userInfoResponse.email;

        // Issue JWT token
        let user = await prisma.user.findUnique({
          where: { email: emails },
        });

        if (!user) {
          return reply.send({
            success: false,
            message: "Invalid email",
          });
        }

        const secret = Buffer.from(process.env.SECRET!, "base64");

        // Issue JWT token
        let signed_token = jwt.sign(
          {
            data: { id: user.id, sessionId: crypto.randomBytes(32).toString("hex") },
          },
          secret,
          { expiresIn: "8h" }
        );

        // Create a session
        await prisma.session.create({
          data: {
            userId: user.id,
            sessionToken: signed_token,
            expires: new Date(Date.now() + 8 * 60 * 60 * 1000),
            userAgent: request.headers["user-agent"] || "",
            ipAddress: request.ip,
          },
        });

        await tracking("user_logged_in_oauth", {});

        // Send Response
        reply.send({
          token: signed_token,
          onboarding: user.firstLogin,
          success: true,
        });
      } catch (error: any) {
        console.error("Authentication error:", error);
        reply.status(403).send({
          success: false,
          error: "OAuth callback error",
          details: error.message,
        });
      }
    }
  );

  // Delete a user
  fastify.delete(
    "/api/v1/auth/user/:id",
    {
      preHandler: requirePermission(["user::delete"]),
      schema: {
        params: {
          type: "object",
          properties: {
            id: { type: "string" },
          },
          required: ["id"],
        },
        response: {
          200: {
            type: "object",
            properties: {
              success: { type: "boolean" },
              message: { type: "string" },
            },
            additionalProperties: true,
          },
        },
      },
    },
    async (request: FastifyRequest, reply: FastifyReply) => {
      const { id } = request.params as { id: string };

      // Check if user exists
      const userToDelete = await prisma.user.findUnique({
        where: { id },
      });

      if (!userToDelete) {
        return reply.code(404).send({
          message: "User not found",
          success: false,
        });
      }

      // Prevent deletion of admin accounts if they're the last admin
      if (userToDelete.isAdmin) {
        const adminCount = await prisma.user.count({
          where: { isAdmin: true },
        });

        if (adminCount <= 1) {
          return reply.code(400).send({
            message: "Cannot delete the last admin account",
            success: false,
          });
        }
      }

      await prisma.notes.deleteMany({ where: { userId: id } });
      await prisma.session.deleteMany({ where: { userId: id } });
      await prisma.notifications.deleteMany({ where: { userId: id } });

      await prisma.user.delete({
        where: { id },
      });

      reply.send({ success: true });
    }
  );

  // User Profile
  fastify.get(
    "/api/v1/auth/profile",
    {
      schema: {
        response: {
          200: {
            type: "object",
            properties: {
              user: { type: "object", additionalProperties: true },
            },
            additionalProperties: true,
          },
        },
      },
    },
    async (request: FastifyRequest, reply: FastifyReply) => {
      const sessionUser = await checkSession(request);

      if (!sessionUser) {
        return reply.code(401).send({
          message: "Unauthorized",
          success: false,
        });
      }

      const user = await prisma.user.findUnique({
        where: { id: sessionUser.id },
      });

      if (!user) {
        return reply.code(401).send({
          message: "Invalid user",
        });
      }

      const businessUnits = user.external_user
        ? await getUserActiveBusinessUnits(user.id)
        : [];

      if (user.external_user && businessUnits.length === 0) {
        return reply.code(403).send({
          success: false,
          code: "no_business_unit",
          message: NO_BUSINESS_UNIT_MESSAGE,
        });
      }

      const config = await prisma.config.findFirst();

      const notifcations = await prisma.notifications.findMany({
        where: { userId: user!.id },
        orderBy: {
          createdAt: "desc",
        },
      });

      const displayName = user!.name && user!.name.trim().length > 0 ? user!.name : user!.email;

      const data = {
        id: user!.id,
        email: user!.email,
        name: displayName,
        isAdmin: user!.isAdmin,
        language: user!.language,
        ticket_created: user!.notify_ticket_created,
        ticket_status_changed: user!.notify_ticket_status_changed,
        ticket_comments: user!.notify_ticket_comments,
        ticket_assigned: user!.notify_ticket_assigned,
        sso_status: config?.sso_active ?? false,
        version: config?.client_version ?? null,
        notifcations,
        external_user: user!.external_user,
        businessUnits,
      };

      await tracking("user_profile", {});

      reply.send({
        user: data,
      });
    }
  );

  // Reset Users password
  fastify.post(
    "/api/v1/auth/reset-password",
    {
      schema: {
        body: {
          type: "object",
          properties: {
            password: { type: "string" },
          },
        },
        response: {
          200: {
            type: "object",
            properties: {
              success: { type: "boolean" },
            },
            additionalProperties: true,
          },
        },
      },
    },
    async (request: FastifyRequest, reply: FastifyReply) => {
      let { password } = request.body as {
        password: string;
      };

      const session = await checkSession(request);

      const hashedPass = await bcrypt.hash(password, 10);

      await prisma.user.update({
        where: { id: session?.id },
        data: {
          password: hashedPass,
        },
      });

      reply.send({
        success: true,
      });
    }
  );

  // Reset password by admin
  fastify.post(
    "/api/v1/auth/admin/reset-password",
    {
      preHandler: requirePermission(["user::manage"]),
      schema: {
        body: {
          type: "object",
          properties: {
            password: { type: "string" },
            user: { type: "string" },
          },
        },
        response: {
          200: {
            type: "object",
            properties: {
              success: { type: "boolean" },
              message: { type: "string" },
            },
            additionalProperties: true,
          },
        },
      },
    },
    async (request: FastifyRequest, reply: FastifyReply) => {
      let { password, user } = request.body as {
        password: string;
        user: string;
      };

      const bearer = request.headers.authorization!.split(" ")[1];
      let session = await prisma.session.findUnique({
        where: {
          sessionToken: bearer,
        },
      });

      const check = await prisma.user.findUnique({
        where: { id: session?.userId },
      });

      if (check?.isAdmin === false) {
        return reply.code(401).send({
          message: "Unauthorized",
        });
      }

      const hashedPass = await bcrypt.hash(password, 10);

      await prisma.user.update({
        where: { id: user },
        data: {
          password: hashedPass,
        },
      });

      reply.send({
        success: true,
      });
    }
  );

  // Update a users profile/config
  fastify.put(
    "/api/v1/auth/profile",
    {
      preHandler: requirePermission(["user::update"]),
      schema: {
        body: {
          type: "object",
          properties: {
            name: { type: "string" },
            email: { type: "string" },
            language: { type: "string" },
          },
        },
        response: {
          200: {
            type: "object",
            properties: {
              user: { type: "object", additionalProperties: true },
            },
            additionalProperties: true,
          },
        },
      },
    },
    async (request: FastifyRequest, reply: FastifyReply) => {
      const session = await checkSession(request);

      const { name, email, language } = request.body as {
        name: string;
        email: string;
        language: string;
      };

      let user = await prisma.user.update({
        where: { id: session?.id },
        data: {
          name: name,
          email: email,
          language: language,
        },
      });

      reply.send({
        user,
      });
    }
  );

  // Update a users Email notification settings
  fastify.put(
    "/api/v1/auth/profile/notifcations/emails",
    {
      preHandler: requirePermission(["user::update"]),
      schema: {
        body: {
          type: "object",
          properties: {
            notify_ticket_created: { type: "boolean" },
            notify_ticket_assigned: { type: "boolean" },
            notify_ticket_comments: { type: "boolean" },
            notify_ticket_status_changed: { type: "boolean" },
          },
        },
        response: {
          200: {
            type: "object",
            properties: {
              user: { type: "object", additionalProperties: true },
            },
            additionalProperties: true,
          },
        },
      },
    },
    async (request: FastifyRequest, reply: FastifyReply) => {
      const session = await checkSession(request);

      const {
        notify_ticket_created,
        notify_ticket_assigned,
        notify_ticket_comments,
        notify_ticket_status_changed,
      } = request.body as any;

      let user = await prisma.user.update({
        where: { id: session?.id },
        data: {
          notify_ticket_created: notify_ticket_created,
          notify_ticket_assigned: notify_ticket_assigned,
          notify_ticket_comments: notify_ticket_comments,
          notify_ticket_status_changed: notify_ticket_status_changed,
        },
      });

      reply.send({
        user,
      });
    }
  );

  // Logout a user (deletes session)
  fastify.get(
    "/api/v1/auth/user/:id/logout",
    {
      schema: {
        params: {
          type: "object",
          properties: {
            id: { type: "string" },
          },
          required: ["id"],
        },
        response: {
          200: {
            type: "object",
            properties: {
              success: { type: "boolean" },
            },
            additionalProperties: true,
          },
        },
      },
    },
    async (request: FastifyRequest, reply: FastifyReply) => {
      const { id } = request.params as { id: string };

      await prisma.session.deleteMany({
        where: { userId: id },
      });

      reply.send({ success: true });
    }
  );

  // Update a users role
  fastify.put(
    "/api/v1/auth/user/role",
    {
      preHandler: requirePermission(["user::manage"]),
      schema: {
        body: {
          type: "object",
          properties: {
            id: { type: "string" },
            role: { type: "boolean" },
          },
        },
        response: {
          200: {
            type: "object",
            properties: {
              success: { type: "boolean" },
              message: { type: "string" },
            },
            additionalProperties: true,
          },
        },
      },
    },
    async (request: FastifyRequest, reply: FastifyReply) => {
      const session = await checkSession(request);

      if (session?.isAdmin) {
        const { id, role } = request.body as { id: string; role: boolean };
        if (role === false) {
          const admins = await prisma.user.findMany({
            where: { isAdmin: true },
          });
          if (admins.length === 1) {
            reply.code(400).send({
              message: "Atleast one admin is required",
              success: false,
            });
            return;
          }
        }
        await prisma.user.update({
          where: { id },
          data: {
            isAdmin: role,
          },
        });

        reply.send({ success: true });
      } else {
        reply.code(401).send({
          message: "Unauthorized",
          success: false,
        });
      }
    }
  );

  // first login
  fastify.post(
    "/api/v1/auth/user/:id/first-login",
    {
      schema: {
        params: {
          type: "object",
          properties: {
            id: { type: "string" },
          },
          required: ["id"],
        },
        response: {
          200: {
            type: "object",
            properties: {
              success: { type: "boolean" },
            },
            additionalProperties: true,
          },
        },
      },
    },
    async (request: FastifyRequest, reply: FastifyReply) => {
      const { id } = request.params as { id: string };

      await prisma.user.update({
        where: { id },
        data: {
          firstLogin: false,
        },
      });

      await tracking("user_first_login", {});

      reply.send({ success: true });
    }
  );

  // Add a new endpoint to list and manage active sessions
  fastify.get(
    "/api/v1/auth/sessions",
    {
      schema: {
        response: {
          200: {
            type: "object",
            properties: {
              sessions: {
                type: "array",
                items: { type: "object", additionalProperties: true },
              },
            },
            additionalProperties: true,
          },
        },
      },
    },
    async (request: FastifyRequest, reply: FastifyReply) => {
      const currentUser = await checkSession(request);
      if (!currentUser) {
        return reply.code(401).send({ message: "Unauthorized" });
      }

      const sessions = await prisma.session.findMany({
        where: { userId: currentUser.id },
        select: {
          id: true,
          userAgent: true,
          ipAddress: true,
          createdAt: true,
          expires: true,
        },
      });

      reply.send({ sessions });
    }
  );

  // Add ability to revoke specific sessions
  fastify.delete(
    "/api/v1/auth/sessions/:sessionId",
    {
      schema: {
        params: {
          type: "object",
          properties: {
            sessionId: { type: "string" },
          },
          required: ["sessionId"],
        },
        response: {
          200: {
            type: "object",
            properties: {
              success: { type: "boolean" },
              message: { type: "string" },
            },
            additionalProperties: true,
          },
        },
      },
    },
    async (request: FastifyRequest, reply: FastifyReply) => {
      const currentUser = await checkSession(request);
      if (!currentUser) {
        return reply.code(401).send({ message: "Unauthorized" });
      }

      const { sessionId } = request.params as { sessionId: string };

      // Only allow users to delete their own sessions
      const session = await prisma.session.findFirst({
        where: {
          id: sessionId,
          userId: currentUser.id,
        },
      });

      if (!session) {
        return reply.code(404).send({ message: "Session not found" });
      }

      await prisma.session.delete({
        where: { id: sessionId },
      });

      reply.send({ success: true });
    }
  );
}
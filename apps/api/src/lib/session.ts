import crypto from "crypto";
import { FastifyRequest } from "fastify";
import jwt from "jsonwebtoken";
import { prisma } from "../prisma";

const SESSION_DURATION_MS = 8 * 60 * 60 * 1000; // 8 hours

export async function createUserSession(
  userId: string,
  request: FastifyRequest
): Promise<{ token: string; expires: Date }> {
  const b64Secret = process.env.SECRET;
  if (!b64Secret) {
    throw new Error("SECRET environment variable is not configured");
  }

  const secret = Buffer.from(b64Secret, "base64");
  const token = jwt.sign(
    {
      data: {
        id: userId,
        sessionId: crypto.randomBytes(32).toString("hex"),
      },
    },
    secret,
    {
      expiresIn: "8h",
      algorithm: "HS256",
    }
  );

  const expires = new Date(Date.now() + SESSION_DURATION_MS);

  await prisma.session.create({
    data: {
      userId,
      sessionToken: token,
      expires,
      userAgent: request.headers["user-agent"] || "",
      ipAddress: request.ip,
    },
  });

  return { token, expires };
}

// Checks session token and returns user object
export async function checkSession(request: FastifyRequest) {
  try {
    const bearer = request.headers.authorization?.split(" ")[1];

    // Fallback: allow cookie-based session for same-origin requests (e.g. clicking attachment links)
    const cookieHeader = request.headers.cookie || "";
    const cookieMatch = cookieHeader
      .split(";")
      .map((v) => v.trim())
      .find((v) => v.startsWith("session="));
    const cookieToken = cookieMatch
      ? decodeURIComponent(cookieMatch.slice("session=".length))
      : null;

    const token = bearer || cookieToken;
    if (!token) return null;

    // Verify JWT token is valid
    var b64string = process.env.SECRET;
    var secret = Buffer.from(b64string!, "base64");

    try {
      jwt.verify(token, secret);
    } catch (e) {
      // Token is invalid or expired
      await prisma.session.delete({
        where: { sessionToken: token },
      });
      return null;
    }

    // Check if session exists and is not expired
    const session = await prisma.session.findUnique({
      where: { sessionToken: token },
      include: { user: true },
    });

    if (!session || session.expires < new Date()) {
      // Session expired or doesn't exist
      if (session) {
        await prisma.session.delete({
          where: { id: session.id },
        });
      }
      return null;
    }

    // Verify the request is coming from the same client
    const currentUserAgent = request.headers["user-agent"];
    const currentIp = request.ip;

    if (
      session.userAgent !== currentUserAgent &&
      session.ipAddress !== currentIp
    ) {
      // Potential session hijacking attempt - invalidate the session
      await prisma.session.delete({
        where: { id: session.id },
      });

      return null;
    }

    return session.user;
  } catch (error) {
    return null;
  }
}

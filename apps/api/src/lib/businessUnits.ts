import { prisma } from "../prisma";

export const NO_BUSINESS_UNIT_MESSAGE =
  "Access Denied: Your account is not aligned to an authorized Business Unit. If you signed in through your organization's identity provider, please contact your application support team for additional information.";

export interface ActiveBusinessUnitSummary {
  id: string;
  name: string;
  slug: string;
  clientId: string;
  clientName: string;
  source?: string;
}

export function getBuGroupPrefix(env: NodeJS.ProcessEnv = process.env): string {
  const raw = String(env.OIDC_BU_GROUP_PREFIX ?? "bu:").trim().toLowerCase();
  return raw.length > 0 ? raw : "bu:";
}

export function slugifyBu(value: string): string {
  return String(value || "")
    .trim()
    .toLowerCase()
    .replace(/[^a-z0-9]+/g, "-")
    .replace(/^-+|-+$/g, "");
}

export function extractBuSlugsFromGroups(
  groups: unknown,
  prefix: string = getBuGroupPrefix()
): string[] {
  if (!Array.isArray(groups)) {
    return [];
  }
  const normalizedPrefix = prefix.trim().toLowerCase();
  const slugs = new Set<string>();

  for (const item of groups) {
    if (typeof item !== "string") continue;
    const cleaned = item.trim().toLowerCase();
    if (!cleaned.startsWith(normalizedPrefix)) continue;
    const slug = slugifyBu(cleaned.slice(normalizedPrefix.length));
    if (slug) {
      slugs.add(slug);
    }
  }

  return Array.from(slugs);
}

export async function findActiveBusinessUnitsBySlugs(
  slugs: string[]
): Promise<ActiveBusinessUnitSummary[]> {
  if (slugs.length === 0) {
    return [];
  }

  const rows = await prisma.businessUnit.findMany({
    where: {
      slug: { in: slugs },
      active: true,
      client: { active: true },
    },
    include: {
      client: { select: { id: true, name: true } },
    },
    orderBy: [{ client: { name: "asc" } }, { name: "asc" }],
  });

  return rows.map((bu) => ({
    id: bu.id,
    name: bu.name,
    slug: bu.slug,
    clientId: bu.clientId,
    clientName: bu.client.name,
  }));
}

export async function getUserActiveBusinessUnits(
  userId: string
): Promise<ActiveBusinessUnitSummary[]> {
  const memberships = await prisma.userBusinessUnit.findMany({
    where: {
      userId,
      businessUnit: {
        active: true,
        client: { active: true },
      },
    },
    include: {
      businessUnit: {
        include: {
          client: { select: { id: true, name: true } },
        },
      },
    },
    orderBy: [
      { businessUnit: { client: { name: "asc" } } },
      { businessUnit: { name: "asc" } },
    ],
  });

  return memberships.map((m) => ({
    id: m.businessUnit.id,
    name: m.businessUnit.name,
    slug: m.businessUnit.slug,
    clientId: m.businessUnit.clientId,
    clientName: m.businessUnit.client.name,
    source: m.source,
  }));
}

export async function getUserManualActiveBusinessUnitCount(
  userId: string
): Promise<number> {
  return prisma.userBusinessUnit.count({
    where: {
      userId,
      source: "manual",
      businessUnit: {
        active: true,
        client: { active: true },
      },
    },
  });
}

export async function syncUserBusinessUnitsFromOidc(
  userId: string,
  matchedBuIds: string[]
): Promise<void> {
  await prisma.$transaction(async (tx) => {
    // Remove revoked OIDC memberships (never touch manual assignments)
    await tx.userBusinessUnit.deleteMany({
      where: {
        userId,
        source: "oidc",
        businessUnitId:
          matchedBuIds.length > 0 ? { notIn: matchedBuIds } : undefined,
      },
    });

    if (matchedBuIds.length === 0) {
      return;
    }

    // Preserve any existing manual memberships for these BUs
    const existing = await tx.userBusinessUnit.findMany({
      where: {
        userId,
        businessUnitId: { in: matchedBuIds },
      },
      select: { businessUnitId: true },
    });
    const existingIds = new Set(existing.map((e) => e.businessUnitId));

    const toCreate = matchedBuIds.filter((id) => !existingIds.has(id));
    if (toCreate.length > 0) {
      await tx.userBusinessUnit.createMany({
        data: toCreate.map((businessUnitId) => ({
          userId,
          businessUnitId,
          source: "oidc",
        })),
        skipDuplicates: true,
      });
    }
  });
}

export function canUserAccessTicket(
  user: {
    id: string;
    email: string;
    external_user: boolean;
    isAdmin: boolean;
  },
  ticket: {
    email?: string | null;
    businessUnitId?: string | null;
  },
  activeBuIds: string[]
): boolean {
  if (!user.external_user || user.isAdmin) {
    return true;
  }

  // External users with 0 active BUs are denied access
  if (activeBuIds.length === 0) {
    return false;
  }

  if (ticket.businessUnitId && activeBuIds.includes(ticket.businessUnitId)) {
    return true;
  }

  if (
    ticket.email &&
    ticket.email.trim().toLowerCase() === user.email.trim().toLowerCase()
  ) {
    return true;
  }

  return false;
}

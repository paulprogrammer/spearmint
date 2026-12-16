import { FastifyInstance, FastifyReply, FastifyRequest } from "fastify";
import { getBuGroupPrefix, slugifyBu } from "../lib/businessUnits";
import { requirePermission } from "../lib/roles";
import { prisma } from "../prisma";

export function businessUnitRoutes(fastify: FastifyInstance) {
  // List all active/all business units (for staff dropdowns & filters)
  fastify.get(
    "/api/v1/business-units/all",
    {
      preHandler: requirePermission(
        ["client::read", "issue::create", "issue::transfer"],
        false
      ),
    },
    async (request: FastifyRequest, reply: FastifyReply) => {
      const businessUnits = await prisma.businessUnit.findMany({
        include: {
          client: { select: { id: true, name: true, active: true } },
          _count: { select: { members: true, tickets: true } },
        },
        orderBy: [{ client: { name: "asc" } }, { name: "asc" }],
      });

      reply.send({
        success: true,
        groupPrefix: getBuGroupPrefix(),
        businessUnits,
      });
    }
  );

  // List business units for a specific client (including members)
  fastify.get(
    "/api/v1/clients/:clientId/business-units",
    {
      preHandler: requirePermission(["client::read"]),
    },
    async (request: FastifyRequest, reply: FastifyReply) => {
      const { clientId } = request.params as { clientId: string };

      const businessUnits = await prisma.businessUnit.findMany({
        where: { clientId },
        include: {
          members: {
            include: {
              user: {
                select: {
                  id: true,
                  name: true,
                  email: true,
                  external_user: true,
                },
              },
            },
            orderBy: { createdAt: "asc" },
          },
          _count: { select: { members: true, tickets: true } },
        },
        orderBy: { name: "asc" },
      });

      reply.send({
        success: true,
        groupPrefix: getBuGroupPrefix(),
        businessUnits,
      });
    }
  );

  // Create a business unit under a client
  fastify.post(
    "/api/v1/clients/:clientId/business-units",
    {
      preHandler: requirePermission(["client::update", "client::create"], false),
      schema: {
        body: {
          type: "object",
          properties: {
            name: { type: "string" },
            slug: { type: "string" },
          },
          required: ["name"],
        },
      },
    },
    async (request: FastifyRequest, reply: FastifyReply) => {
      const { clientId } = request.params as { clientId: string };
      const { name, slug } = request.body as { name: string; slug?: string };

      const client = await prisma.client.findUnique({ where: { id: clientId } });
      if (!client) {
        return reply.code(404).send({
          success: false,
          message: "Client not found",
        });
      }

      const trimmedName = name.trim();
      const normalizedSlug = slugifyBu(slug || `${client.name}-${trimmedName}`);
      if (!trimmedName || !normalizedSlug) {
        return reply.code(400).send({
          success: false,
          message: "Business Unit name and valid slug are required",
        });
      }

      try {
        const businessUnit = await prisma.businessUnit.create({
          data: {
            clientId,
            name: trimmedName,
            slug: normalizedSlug,
            active: true,
          },
          include: {
            members: {
              include: {
                user: {
                  select: { id: true, name: true, email: true, external_user: true },
                },
              },
            },
            _count: { select: { members: true, tickets: true } },
          },
        });

        return reply.send({
          success: true,
          businessUnit,
        });
      } catch (err: any) {
        if (err?.code === "P2002") {
          return reply.code(409).send({
            success: false,
            message:
              "A Business Unit with that name or Authentik slug already exists.",
          });
        }
        throw err;
      }
    }
  );

  // Update a business unit
  fastify.put(
    "/api/v1/business-units/:id",
    {
      preHandler: requirePermission(["client::update"]),
      schema: {
        body: {
          type: "object",
          properties: {
            name: { type: "string" },
            slug: { type: "string" },
            active: { type: "boolean" },
          },
        },
      },
    },
    async (request: FastifyRequest, reply: FastifyReply) => {
      const { id } = request.params as { id: string };
      const { name, slug, active } = request.body as {
        name?: string;
        slug?: string;
        active?: boolean;
      };

      const existing = await prisma.businessUnit.findUnique({
        where: { id },
        include: { client: { select: { id: true, active: true } } },
      });

      if (!existing) {
        return reply.code(404).send({
          success: false,
          message: "Business Unit not found",
        });
      }

      // Enforce invariant: an active Client must have at least one active Business Unit
      if (active === false && existing.active && existing.client.active) {
        const otherActiveCount = await prisma.businessUnit.count({
          where: {
            clientId: existing.clientId,
            active: true,
            id: { not: existing.id },
          },
        });
        if (otherActiveCount === 0) {
          return reply.code(400).send({
            success: false,
            message: "A client must have at least one active Business Unit.",
          });
        }
      }

      const data: any = {};
      if (typeof name === "string" && name.trim()) {
        data.name = name.trim();
      }
      if (typeof slug === "string" && slug.trim()) {
        const normalizedSlug = slugifyBu(slug);
        if (!normalizedSlug) {
          return reply.code(400).send({
            success: false,
            message: "Invalid slug",
          });
        }
        data.slug = normalizedSlug;
      }
      if (typeof active === "boolean") {
        data.active = active;
      }

      try {
        const businessUnit = await prisma.businessUnit.update({
          where: { id },
          data,
        });
        return reply.send({ success: true, businessUnit });
      } catch (err: any) {
        if (err?.code === "P2002") {
          return reply.code(409).send({
            success: false,
            message:
              "A Business Unit with that name or Authentik slug already exists.",
          });
        }
        throw err;
      }
    }
  );

  // Delete a business unit (enforcing >=1 BU per Client invariant)
  fastify.delete(
    "/api/v1/business-units/:id",
    {
      preHandler: requirePermission(["client::delete", "client::update"], false),
    },
    async (request: FastifyRequest, reply: FastifyReply) => {
      const { id } = request.params as { id: string };

      const existing = await prisma.businessUnit.findUnique({
        where: { id },
        include: { _count: { select: { tickets: true } } },
      });

      if (!existing) {
        return reply.code(404).send({
          success: false,
          message: "Business Unit not found",
        });
      }

      const otherActiveCount = await prisma.businessUnit.count({
        where: {
          clientId: existing.clientId,
          active: true,
          id: { not: existing.id },
        },
      });

      if (otherActiveCount === 0) {
        return reply.code(400).send({
          success: false,
          message:
            "Cannot delete the last active Business Unit of a client. Create another Business Unit first or delete the client.",
        });
      }

      await prisma.businessUnit.delete({ where: { id } });

      return reply.send({ success: true });
    }
  );

  // Add a member to a business unit (supports existing userId OR pre-staging by email + name)
  fastify.post(
    "/api/v1/business-units/:id/members",
    {
      preHandler: requirePermission(["client::update", "user::manage"], false),
      schema: {
        body: {
          type: "object",
          properties: {
            userId: { type: "string" },
            email: { type: "string" },
            name: { type: "string" },
          },
        },
      },
    },
    async (request: FastifyRequest, reply: FastifyReply) => {
      const { id } = request.params as { id: string };
      const { userId, email, name } = request.body as {
        userId?: string;
        email?: string;
        name?: string;
      };

      const bu = await prisma.businessUnit.findUnique({ where: { id } });
      if (!bu) {
        return reply.code(404).send({
          success: false,
          message: "Business Unit not found",
        });
      }

      let targetUserId = userId;
      if (!targetUserId && email) {
        const normalizedEmail = email.trim().toLowerCase();
        const displayName =
          (name && name.trim()) || normalizedEmail.split("@")[0] || "Customer";
        const user = await prisma.user.upsert({
          where: { email: normalizedEmail },
          update: {},
          create: {
            email: normalizedEmail,
            name: displayName,
            password: null,
            isAdmin: false,
            external_user: true,
            firstLogin: false,
            language: "en",
          },
        });
        targetUserId = user.id;
      }

      if (!targetUserId) {
        return reply.code(400).send({
          success: false,
          message: "Provide either userId or email to add a Business Unit member.",
        });
      }

      const membership = await prisma.userBusinessUnit.upsert({
        where: {
          userId_businessUnitId: {
            userId: targetUserId,
            businessUnitId: id,
          },
        },
        update: { source: "manual" },
        create: {
          userId: targetUserId,
          businessUnitId: id,
          source: "manual",
        },
        include: {
          user: {
            select: { id: true, name: true, email: true, external_user: true },
          },
        },
      });

      return reply.send({ success: true, membership });
    }
  );

  // Remove a member from a business unit
  fastify.delete(
    "/api/v1/business-units/:id/members/:userId",
    {
      preHandler: requirePermission(["client::update", "user::manage"], false),
    },
    async (request: FastifyRequest, reply: FastifyReply) => {
      const { id, userId } = request.params as { id: string; userId: string };

      await prisma.userBusinessUnit.deleteMany({
        where: { businessUnitId: id, userId },
      });

      return reply.send({ success: true });
    }
  );

  // List external users with their aligned business units (for Admin UI)
  fastify.get(
    "/api/v1/users/external",
    {
      preHandler: requirePermission(["user::manage", "client::read"], false),
    },
    async (request: FastifyRequest, reply: FastifyReply) => {
      const users = await prisma.user.findMany({
        where: { external_user: true },
        select: {
          id: true,
          name: true,
          email: true,
          createdAt: true,
          businessUnits: {
            include: {
              businessUnit: {
                include: {
                  client: { select: { id: true, name: true, active: true } },
                },
              },
            },
          },
        },
        orderBy: { email: "asc" },
      });

      reply.send({
        success: true,
        users: users.map((u) => ({
          id: u.id,
          name: u.name,
          email: u.email,
          createdAt: u.createdAt,
          businessUnits: u.businessUnits.map((m) => ({
            id: m.businessUnit.id,
            name: m.businessUnit.name,
            slug: m.businessUnit.slug,
            active: m.businessUnit.active && m.businessUnit.client.active,
            clientId: m.businessUnit.clientId,
            clientName: m.businessUnit.client.name,
            source: m.source,
          })),
        })),
      });
    }
  );
}

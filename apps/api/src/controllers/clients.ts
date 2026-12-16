import { FastifyInstance, FastifyReply, FastifyRequest } from "fastify";
import { getBuGroupPrefix, slugifyBu } from "../lib/businessUnits";
import { track } from "../lib/hog";
import { requirePermission } from "../lib/roles";
import { prisma } from "../prisma";

export function clientRoutes(fastify: FastifyInstance) {
  // Register a new client with its mandatory initial Business Unit
  fastify.post(
    "/api/v1/client/create",
    {
      preHandler: requirePermission(["client::create"]),
      schema: {
        body: {
          type: "object",
          properties: {
            name: { type: "string" },
            email: { type: "string" },
            number: { type: ["string", "number"] },
            contactName: { type: "string" },
            notes: { type: "string" },
            initialBusinessUnitName: { type: "string" },
            initialBusinessUnitSlug: { type: "string" },
          },
          required: ["name", "initialBusinessUnitName"],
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
      const {
        name,
        email,
        number,
        contactName,
        notes,
        initialBusinessUnitName,
        initialBusinessUnitSlug,
      }: any = request.body;

      const clientName = String(name || "").trim();
      const buName = String(initialBusinessUnitName || "").trim();
      const buSlug = slugifyBu(
        initialBusinessUnitSlug || `${clientName}-${buName}`
      );

      if (!clientName || !buName || !buSlug) {
        return reply.code(400).send({
          success: false,
          message:
            "Client name, initial Business Unit name, and valid slug are required.",
        });
      }

      try {
        const result = await prisma.$transaction(async (tx) => {
          const client = await tx.client.create({
            data: {
              name: clientName,
              contactName: contactName ? String(contactName).trim() : null,
              email: email ? String(email).trim().toLowerCase() : null,
              number:
                number !== undefined && number !== null && String(number).trim()
                  ? String(number).trim()
                  : null,
              notes: notes ? String(notes).trim() : null,
              active: true,
            },
          });

          const businessUnit = await tx.businessUnit.create({
            data: {
              clientId: client.id,
              name: buName,
              slug: buSlug,
              active: true,
            },
          });

          return { client, businessUnit };
        });

        const hog = track();
        hog.capture({
          event: "client_created",
          distinctId: result.client.id,
        });

        return reply.send({
          success: true,
          client: result.client,
          businessUnit: result.businessUnit,
        });
      } catch (err: any) {
        if (err?.code === "P2002") {
          return reply.code(409).send({
            success: false,
            message:
              "A Business Unit with that Authentik group slug already exists.",
          });
        }
        throw err;
      }
    }
  );

  // Update client
  fastify.post(
    "/api/v1/client/update",
    {
      preHandler: requirePermission(["client::update"]),
      schema: {
        body: {
          type: "object",
          properties: {
            id: { type: "string" },
            name: { type: "string" },
            email: { type: "string" },
            number: { type: ["string", "number"] },
            contactName: { type: "string" },
            notes: { type: "string" },
            active: { type: "boolean" },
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
      const { name, email, number, contactName, notes, active, id }: any =
        request.body;

      const data: any = {};
      if (typeof name === "string" && name.trim()) data.name = name.trim();
      if (email !== undefined)
        data.email = email ? String(email).trim().toLowerCase() : null;
      if (contactName !== undefined)
        data.contactName = contactName ? String(contactName).trim() : null;
      if (number !== undefined)
        data.number =
          number !== null && String(number).trim()
            ? String(number).trim()
            : null;
      if (notes !== undefined) data.notes = notes ? String(notes).trim() : null;
      if (typeof active === "boolean") data.active = active;

      const client = await prisma.client.update({
        where: { id },
        data,
      });

      reply.send({
        success: true,
        client,
      });
    }
  );

  // Get all clients with their Business Units
  fastify.get(
    "/api/v1/clients/all",
    {
      preHandler: requirePermission(["client::read", "issue::transfer"], false),
      schema: {
        response: {
          200: {
            type: "object",
            properties: {
              success: { type: "boolean" },
              clients: {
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
      const clients = await prisma.client.findMany({
        include: {
          businessUnits: {
            include: {
              _count: { select: { members: true, tickets: true } },
            },
            orderBy: { name: "asc" },
          },
          _count: { select: { tickets: true, businessUnits: true } },
        },
        orderBy: { name: "asc" },
      });

      reply.send({
        success: true,
        groupPrefix: getBuGroupPrefix(),
        clients,
      });
    }
  );

  // Get single client detail with Business Units and members
  fastify.get(
    "/api/v1/client/:id",
    {
      preHandler: requirePermission(["client::read"]),
    },
    async (request: FastifyRequest, reply: FastifyReply) => {
      const { id } = request.params as { id: string };
      const client = await prisma.client.findUnique({
        where: { id },
        include: {
          businessUnits: {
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
          },
          _count: { select: { tickets: true } },
        },
      });

      if (!client) {
        return reply.code(404).send({
          success: false,
          message: "Client not found",
        });
      }

      reply.send({
        success: true,
        groupPrefix: getBuGroupPrefix(),
        client,
      });
    }
  );

  // Delete client (cascades BusinessUnits & UserBusinessUnit links; preserves User rows)
  fastify.delete(
    "/api/v1/clients/:id/delete-client",
    {
      preHandler: requirePermission(["client::delete"]),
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
      const { id }: any = request.params;

      await prisma.client.delete({ where: { id } });

      reply.send({
        success: true,
      });
    }
  );
}

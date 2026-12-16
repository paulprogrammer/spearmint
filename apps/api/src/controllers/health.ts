import { FastifyInstance, FastifyReply, FastifyRequest } from "fastify";
import { prisma } from "../prisma";
import {
  buildDeepHealthReport,
  buildLivenessReport,
  buildReadinessReport,
  buildShallowHealthReport,
  HealthDependencies,
} from "../lib/health";

const healthDeps: HealthDependencies = {
  pingDatabase: async () => {
    await prisma.$queryRaw`SELECT 1`;
  },
};

export function healthRoutes(fastify: FastifyInstance) {
  const handleLiveness = async (_request: FastifyRequest, reply: FastifyReply) => {
    return reply.code(200).send(buildLivenessReport());
  };

  const handleReadiness = async (_request: FastifyRequest, reply: FastifyReply) => {
    const report = await buildReadinessReport(healthDeps);
    return reply.code(report.healthy ? 200 : 503).send(report);
  };

  const handleShallow = async (_request: FastifyRequest, reply: FastifyReply) => {
    return reply.code(200).send(buildShallowHealthReport());
  };

  const handleDeep = async (_request: FastifyRequest, reply: FastifyReply) => {
    const report = await buildDeepHealthReport(healthDeps);
    return reply.code(report.healthy ? 200 : 503).send(report);
  };

  // Standard Kubernetes & GCP tripartite endpoints (root paths for Service/pod probes)
  fastify.get("/livez", { schema: { tags: ["health"], summary: "Liveness probe" } }, handleLiveness);
  fastify.get("/readyz", { schema: { tags: ["health"], summary: "Readiness probe" } }, handleReadiness);
  fastify.get("/healthz", { schema: { tags: ["health"], summary: "Legacy health check" } }, handleShallow);
  fastify.get("/healthz/shallow", { schema: { tags: ["health"], summary: "Shallow health check" } }, handleShallow);
  fastify.get("/healthz/deep", { schema: { tags: ["health"], summary: "Deep health check" } }, handleDeep);

  // Gateway-routable aliases under /api/v1
  fastify.get("/api/v1/livez", { schema: { tags: ["health"], summary: "API liveness probe" } }, handleLiveness);
  fastify.get("/api/v1/readyz", { schema: { tags: ["health"], summary: "API readiness probe" } }, handleReadiness);
  fastify.get("/api/v1/healthz", { schema: { tags: ["health"], summary: "API legacy health check" } }, handleShallow);
  fastify.get("/api/v1/healthz/shallow", { schema: { tags: ["health"], summary: "API shallow health check" } }, handleShallow);
  fastify.get("/api/v1/healthz/deep", { schema: { tags: ["health"], summary: "API deep health check" } }, handleDeep);
}

# Multi-stage Debian 12 -> Distroless build for Pepperminto API
# Targets:
#   deps             : cacheable dependency builder image (rebuild only when package.json / pnpm-lock.yaml change)
#   migrate          : node:22-bookworm-slim with Prisma CLI for Kubernetes initContainer/Job migrations
#   runner (default) : gcr.io/distroless/nodejs22-debian12:nonroot (pure prod deps, no Prisma CLI/Studio)
#
# Inner-loop / CI reuse:
#   podman build --platform linux/amd64 -f apps/api/Dockerfile --target deps -t <reg>/pepperminto-api-builder:latest .
#   podman build --platform linux/amd64 -f apps/api/Dockerfile --build-arg BUILDER_IMAGE=<reg>/pepperminto-api-builder:latest -t <reg>/pepperminto-api:<tag> .

ARG BUILDER_IMAGE=deps

FROM node:22-bookworm-slim AS deps
WORKDIR /app
RUN apt-get update && apt-get install -y --no-install-recommends ca-certificates openssl && \
    rm -rf /var/lib/apt/lists/* && \
    corepack enable && corepack prepare pnpm@10.34.10 --activate
COPY package.json pnpm-lock.yaml pnpm-workspace.yaml ./
COPY apps/api/package.json ./apps/api/package.json
RUN --mount=type=cache,id=pnpm-store,target=/root/.local/share/pnpm/store \
    pnpm install --filter api... --frozen-lockfile --ignore-scripts

FROM ${BUILDER_IMAGE} AS build
WORKDIR /app
COPY apps/api ./apps/api
RUN pnpm --filter api exec prisma generate --schema ./src/prisma/schema.prisma && \
    pnpm --filter api build

# Deploy pure production dependencies and strip Prisma CLI/Studio peer-dep bloat (for runner only)
FROM build AS api-slim
RUN --mount=type=cache,id=pnpm-store,target=/root/.local/share/pnpm/store \
    pnpm --filter api deploy --prod --legacy /prod/api-slim && \
    cp -r /app/apps/api/dist /prod/api-slim/dist && \
    cd /prod/api-slim && /app/apps/api/node_modules/.bin/prisma generate --schema ./src/prisma/schema.prisma && \
    rm -rf \
      /prod/api-slim/src \
      /prod/api-slim/prisma.config.ts \
      /prod/api-slim/node_modules/.pnpm/prisma@* \
      /prod/api-slim/node_modules/.pnpm/@prisma+engines@* \
      /prod/api-slim/node_modules/.pnpm/@prisma+studio-core@* \
      /prod/api-slim/node_modules/.pnpm/@prisma+dev@* \
      /prod/api-slim/node_modules/.pnpm/@prisma+config@* \
      /prod/api-slim/node_modules/.pnpm/@prisma+query-plan-executor@* \
      /prod/api-slim/node_modules/.pnpm/@electric-sql+pglite@* \
      /prod/api-slim/node_modules/.pnpm/effect@* \
      /prod/api-slim/node_modules/.pnpm/react-dom@* \
      /prod/api-slim/node_modules/.pnpm/react@* \
      /prod/api-slim/node_modules/.pnpm/chevrotain@* \
      /prod/api-slim/node_modules/.pnpm/remeda@* \
      /prod/api-slim/node_modules/.pnpm/fast-check@* \
      /prod/api-slim/node_modules/.pnpm/typescript@* \
      /prod/api-slim/node_modules/.pnpm/web-streams-polyfill@* \
      /prod/api-slim/node_modules/.pnpm/lodash@*

#
# Target: migrate (for Kubernetes initContainer / pre-upgrade Job)
#
FROM node:22-bookworm-slim AS migrate
WORKDIR /app
ENV NODE_ENV=production
RUN apt-get update && apt-get install -y --no-install-recommends ca-certificates openssl && \
    rm -rf /var/lib/apt/lists/*
COPY --from=build /app/node_modules ./node_modules
COPY --from=build /app/apps/api/node_modules ./apps/api/node_modules
COPY --from=build /app/apps/api/package.json ./apps/api/package.json
COPY --from=build /app/apps/api/prisma.config.ts ./apps/api/prisma.config.ts
COPY --from=build /app/apps/api/src/prisma ./apps/api/src/prisma
WORKDIR /app/apps/api
CMD ["./node_modules/.bin/prisma", "migrate", "deploy", "--schema", "./src/prisma/schema.prisma"]

#
# Target: runner (default) - Google Distroless Node.js 22 (nonroot UID 65532)
#
FROM gcr.io/distroless/nodejs22-debian12:nonroot AS runner
WORKDIR /app
ENV NODE_ENV=production
ENV PORT=3001
ENV SKIP_STARTUP_MIGRATIONS=true
COPY --from=api-slim /prod/api-slim ./
EXPOSE 3001
CMD ["/app/dist/main.js"]

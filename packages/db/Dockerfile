# Standalone Prisma schema migration image for Spearmint (Kubernetes initContainer / Job)
# Zero dependency on legacy Node.js API code.
#
# Build:
#   podman build --platform linux/amd64 -f packages/db/Dockerfile -t localhost/spearmint-migrate:0.3.4 .

FROM node:22-bookworm-slim AS migrate
WORKDIR /app
ENV NODE_ENV=production
RUN apt-get update && apt-get install -y --no-install-recommends ca-certificates openssl && \
    rm -rf /var/lib/apt/lists/* && \
    corepack enable && corepack prepare pnpm@10.34.10 --activate
COPY packages/db/package.json ./package.json
RUN --mount=type=cache,id=pnpm-store,target=/root/.local/share/pnpm/store \
    pnpm install --prod
COPY packages/db/prisma.config.ts ./prisma.config.ts
COPY packages/db/prisma ./prisma
CMD ["./node_modules/.bin/prisma", "migrate", "deploy", "--schema", "./prisma/schema.prisma"]

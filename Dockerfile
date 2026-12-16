FROM node:22-alpine AS base

RUN apk add --no-cache libc6-compat git ca-certificates openssh && \
    corepack enable && corepack prepare pnpm@10.26.2 --activate

#
# Build API (turbo prune -> install -> prisma generate -> build -> prod deploy)
#
FROM base AS api_builder
WORKDIR /app
COPY pnpm-lock.yaml pnpm-workspace.yaml turbo.json package.json ./
COPY . .
RUN --mount=type=cache,id=pnpm-store,target=/root/.local/share/pnpm/store \
    pnpm dlx turbo@2.7.2 prune --scope=api --docker

FROM base AS api_installer
WORKDIR /app
COPY .gitignore .gitignore
COPY --from=api_builder /app/out/json/ .
COPY --from=api_builder /app/out/pnpm-lock.yaml ./pnpm-lock.yaml
RUN --mount=type=cache,id=pnpm-store,target=/root/.local/share/pnpm/store \
    pnpm install --no-frozen-lockfile --ignore-scripts
COPY --from=api_builder /app/out/full/ .
COPY turbo.json /app/turbo.json
RUN pnpm --filter api exec prisma generate --schema ./src/prisma/schema.prisma && \
    pnpm --filter api build
RUN --mount=type=cache,id=pnpm-store,target=/root/.local/share/pnpm/store \
    pnpm --filter api deploy --prod --legacy /prod/api && \
    cp -r /app/apps/api/dist /prod/api/dist && \
    mkdir -p /prod/api/src && \
    cp -r /app/apps/api/src/prisma /prod/api/src/prisma && \
    cp /app/apps/api/prisma.config.ts /prod/api/prisma.config.ts && \
    cd /prod/api && ./node_modules/.bin/prisma generate --schema ./src/prisma/schema.prisma

#
# Build Client (turbo prune -> install -> build -> standalone output)
#
FROM base AS client_builder
WORKDIR /app
COPY pnpm-lock.yaml pnpm-workspace.yaml turbo.json package.json ./
COPY . .
RUN --mount=type=cache,id=pnpm-store,target=/root/.local/share/pnpm/store \
    pnpm dlx turbo@2.7.2 prune --scope=client --docker

FROM base AS client_installer
WORKDIR /app
COPY .gitignore .gitignore
COPY --from=client_builder /app/out/json/ .
COPY --from=client_builder /app/out/pnpm-lock.yaml ./pnpm-lock.yaml
RUN --mount=type=cache,id=pnpm-store,target=/root/.local/share/pnpm/store \
    pnpm install --no-frozen-lockfile
COPY --from=client_builder /app/out/full/ .
COPY turbo.json /app/turbo.json
ENV NEXT_TELEMETRY_DISABLED=1
ENV SKIP_TYPECHECK=1

ARG API_URL
ENV API_URL=$API_URL

ARG BASE_URL
ENV BASE_URL=$BASE_URL

ARG DASHBOARD_URL
ENV DASHBOARD_URL=$DASHBOARD_URL

ARG KNOWLEDGE_BASE_URL
ENV KNOWLEDGE_BASE_URL=$KNOWLEDGE_BASE_URL

RUN pnpm turbo run build --filter=client...

#
# Lean Runtime: Alpine without git/openssh or unpruned .pnpm stores
#
FROM node:22-alpine AS runner
WORKDIR /app
ENV NODE_ENV=production

RUN apk add --no-cache libc6-compat ca-certificates && \
    npm install -g pm2 && \
    npm cache clean --force

# Pruned API runtime (prod node_modules + dist + prisma schema/migrations)
COPY --from=api_installer /prod/api ./apps/api

# Self-contained Next.js standalone runtime (includes only traced runtime deps)
COPY --from=client_installer /app/apps/client/.next/standalone ./client
COPY --from=client_installer /app/apps/client/.next/static ./client/apps/client/.next/static
COPY --from=client_installer /app/apps/client/public ./client/apps/client/public

COPY ecosystem.config.js ./ecosystem.config.js

EXPOSE 3000 3001
CMD ["pm2-runtime", "ecosystem.config.js"]

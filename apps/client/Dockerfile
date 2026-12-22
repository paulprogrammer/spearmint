# Multi-stage Vite SPA build -> nginx:alpine-slim for Pepperminto Client
# Targets:
#   deps   : cacheable dependency builder image (rebuild only when package.json / pnpm-lock.yaml change)
#   runner : minimal nginx:alpine-slim serving prebuilt Vite static assets
#
# Inner-loop / CI reuse:
#   podman build --platform linux/amd64 -f apps/client/Dockerfile --target deps -t <reg>/pepperminto-client-builder:latest .
#   podman build --platform linux/amd64 -f apps/client/Dockerfile --build-arg BUILDER_IMAGE=<reg>/pepperminto-client-builder:latest -t <reg>/pepperminto-client:<tag> .

ARG BUILDER_IMAGE=deps

FROM node:22-alpine AS deps
WORKDIR /app
RUN apk add --no-cache libc6-compat && \
    corepack enable && corepack prepare pnpm@10.34.10 --activate
COPY package.json pnpm-lock.yaml pnpm-workspace.yaml ./
COPY apps/client/package.json ./apps/client/package.json
COPY packages/contracts/package.json ./packages/contracts/package.json
RUN --mount=type=cache,id=pnpm-store,target=/root/.local/share/pnpm/store \
    pnpm install --filter client... --frozen-lockfile --ignore-scripts

FROM ${BUILDER_IMAGE} AS build
WORKDIR /app
COPY packages/contracts ./packages/contracts
COPY apps/client ./apps/client

RUN pnpm --filter client build

#
# Runtime: minimal nginx:alpine-slim serving prebuilt Vite static assets
#
FROM nginx:alpine-slim AS runner
ENV TENANCY_UPSTREAM=spearmint-tenancy:3002
ENV STORAGE_UPSTREAM=spearmint-storage:3003
ENV IDENTITY_UPSTREAM=spearmint-identity:3004
ENV TICKETS_UPSTREAM=spearmint-tickets:3005
ENV KNOWLEDGE_UPSTREAM=spearmint-knowledge:3006
ENV INTEGRATIONS_UPSTREAM=spearmint-integrations:3007
ENV ADMIN_UPSTREAM=spearmint-admin:3008
ENV NGINX_ENVSUBST_FILTER="TENANCY_UPSTREAM|STORAGE_UPSTREAM|IDENTITY_UPSTREAM|TICKETS_UPSTREAM|KNOWLEDGE_UPSTREAM|INTEGRATIONS_UPSTREAM|ADMIN_UPSTREAM"
ENV BASE_URL=""
ENV DASHBOARD_URL=""
ENV KNOWLEDGE_BASE_URL=""
ENV API_BASE_URL=""

COPY apps/client/nginx.conf.template /etc/nginx/templates/default.conf.template
COPY --chmod=0755 apps/client/40-runtime-config.sh /docker-entrypoint.d/40-runtime-config.sh
COPY --from=build /app/apps/client/dist /usr/share/nginx/html

EXPOSE 3000

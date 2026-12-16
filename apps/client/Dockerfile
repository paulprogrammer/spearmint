# Multi-stage static Next.js export -> nginx:alpine-slim for Pepperminto Client
FROM node:22-alpine AS builder
WORKDIR /app
RUN apk add --no-cache libc6-compat && \
    corepack enable && corepack prepare pnpm@10.26.2 --activate
COPY pnpm-lock.yaml pnpm-workspace.yaml turbo.json package.json ./
COPY . .
RUN --mount=type=cache,id=pnpm-store,target=/root/.local/share/pnpm/store \
    pnpm dlx turbo@2.7.2 prune --scope=client --docker

FROM node:22-alpine AS installer
WORKDIR /app
RUN apk add --no-cache libc6-compat && \
    corepack enable && corepack prepare pnpm@10.26.2 --activate
COPY .gitignore .gitignore
COPY --from=builder /app/out/json/ .
COPY --from=builder /app/out/pnpm-lock.yaml ./pnpm-lock.yaml
RUN --mount=type=cache,id=pnpm-store,target=/root/.local/share/pnpm/store \
    pnpm install --no-frozen-lockfile
COPY --from=builder /app/out/full/ .
COPY turbo.json /app/turbo.json

# Static export does not support Next.js API routes; Nginx / Gateway handles /api/v1/*
RUN rm -rf /app/apps/client/pages/api

ENV NEXT_TELEMETRY_DISABLED=1
ENV SKIP_TYPECHECK=1

ARG BASE_URL
ENV BASE_URL=$BASE_URL

ARG DASHBOARD_URL
ENV DASHBOARD_URL=$DASHBOARD_URL

ARG KNOWLEDGE_BASE_URL
ENV KNOWLEDGE_BASE_URL=$KNOWLEDGE_BASE_URL

RUN pnpm turbo run build --filter=client...

#
# Runtime: minimal nginx:alpine-slim serving prebuilt static assets
#
FROM nginx:alpine-slim AS runner
ENV API_UPSTREAM=pepperminto-api:3001
ENV NGINX_ENVSUBST_FILTER=API_UPSTREAM

COPY apps/client/nginx.conf.template /etc/nginx/templates/default.conf.template
COPY --from=installer /app/apps/client/out /usr/share/nginx/html

EXPOSE 3000

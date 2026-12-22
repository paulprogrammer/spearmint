# Portable Playwright E2E runner image for Spearmint Client
# Build:
#   podman build -f apps/client/e2e/Dockerfile -t localhost/spearmint-playwright:0.1.0 apps/client/e2e
# Run against a local or remote Spearmint client URL:
#   podman run --rm --network=host -e E2E_BASE_URL=http://127.0.0.1:3000 localhost/spearmint-playwright:0.1.0

FROM mcr.microsoft.com/playwright:v1.52.0-noble

WORKDIR /e2e

COPY package.json ./
RUN npm install --omit=dev --no-audit --no-fund

COPY playwright.config.ts ./
COPY tests ./tests

ENV CI=1
ENTRYPOINT ["npx", "playwright", "test"]

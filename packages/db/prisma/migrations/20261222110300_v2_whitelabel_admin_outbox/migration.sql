-- CreateEnum
CREATE TYPE "DomainSurface" AS ENUM ('portal', 'kb', 'both');

-- CreateEnum
CREATE TYPE "DomainStatus" AS ENUM ('pending', 'verified', 'active', 'disabled');

-- CreateEnum
CREATE TYPE "OutboxStatus" AS ENUM ('pending', 'leased', 'delivered', 'failed', 'dead_letter');

-- AlterTable
ALTER TABLE "BusinessUnit" ALTER COLUMN "updatedAt" DROP DEFAULT;

-- AlterTable
ALTER TABLE "_RoleToUser" ADD CONSTRAINT "_RoleToUser_AB_pkey" PRIMARY KEY ("A", "B");

-- DropIndex
DROP INDEX "_RoleToUser_AB_unique";

-- AlterTable
ALTER TABLE "knowledgeBase" ADD COLUMN     "clientId" TEXT;

-- CreateTable
CREATE TABLE "PlatformConfig" (
    "id" TEXT NOT NULL DEFAULT 'default',
    "createdAt" TIMESTAMP(3) NOT NULL DEFAULT CURRENT_TIMESTAMP,
    "updatedAt" TIMESTAMP(3) NOT NULL,
    "defaultSiteName" TEXT NOT NULL DEFAULT 'Spearmint',
    "defaultTitle" TEXT NOT NULL DEFAULT 'Support & Help Center',
    "defaultSubtitle" TEXT,
    "defaultLogoUrl" TEXT,
    "defaultFaviconUrl" TEXT,
    "defaultPrimaryColor" TEXT NOT NULL DEFAULT '#0f766e',
    "defaultAccentColor" TEXT NOT NULL DEFAULT '#14b8a6',
    "defaultFooterText" TEXT,
    "defaultSupportEmail" TEXT,
    "defaultCustomCss" TEXT,
    "defaultOidcIssuer" TEXT NOT NULL DEFAULT '',
    "defaultOidcClientId" TEXT NOT NULL DEFAULT '',
    "defaultOidcAuthorizationUrl" TEXT NOT NULL DEFAULT '',
    "defaultOidcButtonLabel" TEXT NOT NULL DEFAULT 'Sign in with SSO',
    "cnameTarget" TEXT NOT NULL DEFAULT 'tickets.barefootcoders.com',
    "telemetryEnabled" BOOLEAN NOT NULL DEFAULT true,
    "telemetryOtlpEndpoint" TEXT NOT NULL DEFAULT '/api/v2/telemetry/v1/traces',
    "telemetrySampleRate" DOUBLE PRECISION NOT NULL DEFAULT 1.0,

    CONSTRAINT "PlatformConfig_pkey" PRIMARY KEY ("id")
);

-- CreateTable
CREATE TABLE "ApprovedConnector" (
    "id" TEXT NOT NULL,
    "createdAt" TIMESTAMP(3) NOT NULL DEFAULT CURRENT_TIMESTAMP,
    "updatedAt" TIMESTAMP(3) NOT NULL,
    "channel" TEXT NOT NULL,
    "provider" TEXT NOT NULL,
    "displayName" TEXT NOT NULL,
    "description" TEXT,
    "configSchema" JSONB NOT NULL DEFAULT '{}',
    "enabled" BOOLEAN NOT NULL DEFAULT true,

    CONSTRAINT "ApprovedConnector_pkey" PRIMARY KEY ("id")
);

-- CreateTable
CREATE TABLE "ClientBrand" (
    "id" TEXT NOT NULL,
    "createdAt" TIMESTAMP(3) NOT NULL DEFAULT CURRENT_TIMESTAMP,
    "updatedAt" TIMESTAMP(3) NOT NULL,
    "clientId" TEXT NOT NULL,
    "siteName" TEXT NOT NULL,
    "title" TEXT NOT NULL,
    "subtitle" TEXT,
    "logoUrl" TEXT,
    "faviconUrl" TEXT,
    "primaryColor" TEXT NOT NULL DEFAULT '#0f766e',
    "accentColor" TEXT NOT NULL DEFAULT '#14b8a6',
    "footerText" TEXT,
    "supportEmail" TEXT,
    "customCss" TEXT,
    "oidcIssuer" TEXT,
    "oidcClientId" TEXT,
    "oidcAuthorizationUrl" TEXT,
    "oidcButtonLabel" TEXT,

    CONSTRAINT "ClientBrand_pkey" PRIMARY KEY ("id")
);

-- CreateTable
CREATE TABLE "CustomDomain" (
    "id" TEXT NOT NULL,
    "createdAt" TIMESTAMP(3) NOT NULL DEFAULT CURRENT_TIMESTAMP,
    "updatedAt" TIMESTAMP(3) NOT NULL,
    "hostname" TEXT NOT NULL,
    "surface" "DomainSurface" NOT NULL DEFAULT 'both',
    "status" "DomainStatus" NOT NULL DEFAULT 'pending',
    "verificationToken" TEXT NOT NULL,
    "verifiedBy" TEXT,
    "overrideReason" TEXT,
    "verifiedAt" TIMESTAMP(3),
    "clientId" TEXT NOT NULL,
    "defaultBusinessUnitId" TEXT,

    CONSTRAINT "CustomDomain_pkey" PRIMARY KEY ("id")
);

-- CreateTable
CREATE TABLE "MessageChannelRoute" (
    "id" TEXT NOT NULL,
    "createdAt" TIMESTAMP(3) NOT NULL DEFAULT CURRENT_TIMESTAMP,
    "updatedAt" TIMESTAMP(3) NOT NULL,
    "clientId" TEXT,
    "channel" TEXT NOT NULL,
    "provider" TEXT NOT NULL,
    "providerConfig" JSONB NOT NULL DEFAULT '{}',
    "priority" INTEGER NOT NULL DEFAULT 100,
    "active" BOOLEAN NOT NULL DEFAULT true,

    CONSTRAINT "MessageChannelRoute_pkey" PRIMARY KEY ("id")
);

-- CreateTable
CREATE TABLE "OutboundMessage" (
    "id" TEXT NOT NULL,
    "createdAt" TIMESTAMP(3) NOT NULL DEFAULT CURRENT_TIMESTAMP,
    "updatedAt" TIMESTAMP(3) NOT NULL,
    "clientId" TEXT,
    "channel" TEXT NOT NULL,
    "eventType" TEXT NOT NULL,
    "recipient" TEXT NOT NULL,
    "templateKey" TEXT NOT NULL,
    "payload" JSONB NOT NULL DEFAULT '{}',
    "status" "OutboxStatus" NOT NULL DEFAULT 'pending',
    "attempts" INTEGER NOT NULL DEFAULT 0,
    "maxAttempts" INTEGER NOT NULL DEFAULT 5,
    "nextAttemptAt" TIMESTAMP(3) NOT NULL DEFAULT CURRENT_TIMESTAMP,
    "lockedBy" TEXT,
    "lockedUntil" TIMESTAMP(3),
    "deliveredAt" TIMESTAMP(3),
    "providerMsgId" TEXT,
    "lastError" TEXT,
    "idempotencyKey" TEXT,
    "traceparent" TEXT,

    CONSTRAINT "OutboundMessage_pkey" PRIMARY KEY ("id")
);

-- CreateIndex
CREATE INDEX "ApprovedConnector_channel_enabled_idx" ON "ApprovedConnector"("channel", "enabled");

-- CreateIndex
CREATE UNIQUE INDEX "ApprovedConnector_channel_provider_key" ON "ApprovedConnector"("channel", "provider");

-- CreateIndex
CREATE UNIQUE INDEX "ClientBrand_clientId_key" ON "ClientBrand"("clientId");

-- CreateIndex
CREATE UNIQUE INDEX "CustomDomain_hostname_key" ON "CustomDomain"("hostname");

-- CreateIndex
CREATE INDEX "CustomDomain_clientId_idx" ON "CustomDomain"("clientId");

-- CreateIndex
CREATE INDEX "CustomDomain_status_idx" ON "CustomDomain"("status");

-- CreateIndex
CREATE INDEX "MessageChannelRoute_clientId_channel_active_priority_idx" ON "MessageChannelRoute"("clientId", "channel", "active", "priority");

-- CreateIndex
CREATE INDEX "MessageChannelRoute_channel_provider_active_idx" ON "MessageChannelRoute"("channel", "provider", "active");

-- CreateIndex
CREATE UNIQUE INDEX "OutboundMessage_idempotencyKey_key" ON "OutboundMessage"("idempotencyKey");

-- CreateIndex
CREATE INDEX "OutboundMessage_status_channel_nextAttemptAt_idx" ON "OutboundMessage"("status", "channel", "nextAttemptAt");

-- CreateIndex
CREATE INDEX "OutboundMessage_clientId_status_idx" ON "OutboundMessage"("clientId", "status");

-- CreateIndex
CREATE INDEX "knowledgeBase_clientId_public_idx" ON "knowledgeBase"("clientId", "public");

-- AddForeignKey
ALTER TABLE "knowledgeBase" ADD CONSTRAINT "knowledgeBase_clientId_fkey" FOREIGN KEY ("clientId") REFERENCES "Client"("id") ON DELETE CASCADE ON UPDATE CASCADE;

-- AddForeignKey
ALTER TABLE "ClientBrand" ADD CONSTRAINT "ClientBrand_clientId_fkey" FOREIGN KEY ("clientId") REFERENCES "Client"("id") ON DELETE CASCADE ON UPDATE CASCADE;

-- AddForeignKey
ALTER TABLE "CustomDomain" ADD CONSTRAINT "CustomDomain_clientId_fkey" FOREIGN KEY ("clientId") REFERENCES "Client"("id") ON DELETE CASCADE ON UPDATE CASCADE;

-- AddForeignKey
ALTER TABLE "CustomDomain" ADD CONSTRAINT "CustomDomain_defaultBusinessUnitId_fkey" FOREIGN KEY ("defaultBusinessUnitId") REFERENCES "BusinessUnit"("id") ON DELETE SET NULL ON UPDATE CASCADE;

-- AddForeignKey
ALTER TABLE "MessageChannelRoute" ADD CONSTRAINT "MessageChannelRoute_clientId_fkey" FOREIGN KEY ("clientId") REFERENCES "Client"("id") ON DELETE CASCADE ON UPDATE CASCADE;

-- AddForeignKey
ALTER TABLE "OutboundMessage" ADD CONSTRAINT "OutboundMessage_clientId_fkey" FOREIGN KEY ("clientId") REFERENCES "Client"("id") ON DELETE SET NULL ON UPDATE CASCADE;


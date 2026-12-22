-- Drop unique constraint on Client.email and allow nullable contact metadata
DROP INDEX IF EXISTS "Client_email_key";
ALTER TABLE "Client" ALTER COLUMN "email" DROP NOT NULL;
ALTER TABLE "Client" ALTER COLUMN "contactName" DROP NOT NULL;

-- Create BusinessUnit table
CREATE TABLE "BusinessUnit" (
    "id" TEXT NOT NULL,
    "createdAt" TIMESTAMP(3) NOT NULL DEFAULT CURRENT_TIMESTAMP,
    "updatedAt" TIMESTAMP(3) NOT NULL DEFAULT CURRENT_TIMESTAMP,
    "name" TEXT NOT NULL,
    "slug" TEXT NOT NULL,
    "active" BOOLEAN NOT NULL DEFAULT true,
    "clientId" TEXT NOT NULL,

    CONSTRAINT "BusinessUnit_pkey" PRIMARY KEY ("id")
);

CREATE UNIQUE INDEX "BusinessUnit_slug_key" ON "BusinessUnit"("slug");
CREATE UNIQUE INDEX "BusinessUnit_clientId_name_key" ON "BusinessUnit"("clientId", "name");
CREATE INDEX "BusinessUnit_clientId_idx" ON "BusinessUnit"("clientId");

ALTER TABLE "BusinessUnit"
  ADD CONSTRAINT "BusinessUnit_clientId_fkey"
  FOREIGN KEY ("clientId") REFERENCES "Client"("id") ON DELETE CASCADE ON UPDATE CASCADE;

-- Create UserBusinessUnit join table
CREATE TABLE "UserBusinessUnit" (
    "userId" TEXT NOT NULL,
    "businessUnitId" TEXT NOT NULL,
    "source" TEXT NOT NULL DEFAULT 'manual',
    "createdAt" TIMESTAMP(3) NOT NULL DEFAULT CURRENT_TIMESTAMP,

    CONSTRAINT "UserBusinessUnit_pkey" PRIMARY KEY ("userId", "businessUnitId")
);

CREATE INDEX "UserBusinessUnit_businessUnitId_idx" ON "UserBusinessUnit"("businessUnitId");

ALTER TABLE "UserBusinessUnit"
  ADD CONSTRAINT "UserBusinessUnit_userId_fkey"
  FOREIGN KEY ("userId") REFERENCES "User"("id") ON DELETE CASCADE ON UPDATE CASCADE;

ALTER TABLE "UserBusinessUnit"
  ADD CONSTRAINT "UserBusinessUnit_businessUnitId_fkey"
  FOREIGN KEY ("businessUnitId") REFERENCES "BusinessUnit"("id") ON DELETE CASCADE ON UPDATE CASCADE;

-- Add businessUnitId to Ticket
ALTER TABLE "Ticket" ADD COLUMN "businessUnitId" TEXT;
CREATE INDEX "Ticket_businessUnitId_idx" ON "Ticket"("businessUnitId");

ALTER TABLE "Ticket"
  ADD CONSTRAINT "Ticket_businessUnitId_fkey"
  FOREIGN KEY ("businessUnitId") REFERENCES "BusinessUnit"("id") ON DELETE SET NULL ON UPDATE CASCADE;

-- Backfill: ensure every existing Client has at least one Default BusinessUnit
INSERT INTO "BusinessUnit" ("id", "createdAt", "updatedAt", "name", "slug", "active", "clientId")
SELECT
    gen_random_uuid()::text,
    CURRENT_TIMESTAMP,
    CURRENT_TIMESTAMP,
    'Default',
    regexp_replace(lower(trim(c."name")), '[^a-z0-9]+', '-', 'g') || '-' || substr(encode(sha256(c."id"::bytea), 'hex'), 1, 6),
    c."active",
    c."id"
FROM "Client" c
WHERE NOT EXISTS (
    SELECT 1 FROM "BusinessUnit" bu WHERE bu."clientId" = c."id"
);

-- Backfill: align existing tickets that have clientId to that client's Default BusinessUnit
UPDATE "Ticket" t
SET "businessUnitId" = bu."id"
FROM "BusinessUnit" bu
WHERE t."clientId" = bu."clientId"
  AND t."businessUnitId" IS NULL;

-- DropIndex
DROP INDEX "knowledgeBase_slug_key";

-- AlterTable
ALTER TABLE "Ticket" ADD COLUMN     "public" BOOLEAN NOT NULL DEFAULT false;

-- AlterTable
ALTER TABLE "knowledgeBase" ALTER COLUMN "clientId" SET NOT NULL;

-- CreateIndex
CREATE INDEX "Ticket_clientId_public_hidden_idx" ON "Ticket"("clientId", "public", "hidden");

-- CreateIndex
CREATE UNIQUE INDEX "knowledgeBase_clientId_slug_key" ON "knowledgeBase"("clientId", "slug");


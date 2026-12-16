import { toast } from "@/shadcn/hooks/use-toast";
import { Button } from "@/shadcn/ui/button";
import { Card, CardContent, CardHeader, CardTitle } from "@/shadcn/ui/card";
import { Input } from "@/shadcn/ui/input";
import { Label } from "@/shadcn/ui/label";
import { getCookie } from "cookies-next";
import Link from "~lib/router";
import { useRouter } from "~lib/router";
import { useState } from "react";

function slugify(value: string): string {
  return value
    .trim()
    .toLowerCase()
    .replace(/[^a-z0-9]+/g, "-")
    .replace(/^-+|-+$/g, "");
}

export default function CreateClientPage() {
  const router = useRouter();
  const token = getCookie("session");

  const [name, setName] = useState("");
  const [email, setEmail] = useState("");
  const [contactMethod, setContactMethod] = useState("");
  const [buName, setBuName] = useState("General");
  const [buSlugManual, setBuSlugManual] = useState("");
  const [saving, setSaving] = useState(false);

  const effectiveSlug = slugify(
    buSlugManual || (name && buName ? `${name}-${buName}` : "")
  );
  const isEnabled =
    name.trim().length > 0 &&
    buName.trim().length > 0 &&
    effectiveSlug.length > 0;

  async function createClient() {
    if (!isEnabled || saving) return;
    setSaving(true);
    try {
      const res = await fetch(`/api/v1/client/create`, {
        method: "POST",
        headers: {
          "Content-Type": "application/json",
          Authorization: "Bearer " + token,
        },
        body: JSON.stringify({
          name: name.trim(),
          email: email.trim() || undefined,
          number: contactMethod.trim() || undefined,
          contactName: contactMethod.trim() || undefined,
          initialBusinessUnitName: buName.trim(),
          initialBusinessUnitSlug: effectiveSlug,
        }),
      }).then((r) => r.json());

      if (res.success === true) {
        toast({
          variant: "default",
          title: "Client created",
          description: `Created ${name.trim()} with Business Unit "${buName.trim()}" (bu:${effectiveSlug}).`,
        });
        if (res.client?.id) {
          router.push(`/admin/clients/${res.client.id}`);
        } else {
          router.push("/admin/clients");
        }
      } else {
        toast({
          variant: "destructive",
          title: "Unable to create client",
          description: res.message || "Please verify the form fields and try again.",
        });
      }
    } finally {
      setSaving(false);
    }
  }

  return (
    <main className="flex-1">
      <div className="relative max-w-3xl mx-auto px-4 md:px-8 py-10 space-y-6">
        <div className="flex items-center justify-between">
          <div>
            <h1 className="text-3xl font-extrabold text-foreground">
              New Client
            </h1>
            <p className="mt-1 text-sm text-muted-foreground">
              Every client requires at least one Business Unit for ticket routing and external user access.
            </p>
          </div>
          <Link
            href="/admin/clients"
            className="text-sm text-muted-foreground hover:text-foreground"
          >
            Back to Clients
          </Link>
        </div>

        <Card className="border-border/60 bg-card/80">
          <CardHeader>
            <CardTitle className="text-lg">Client Account</CardTitle>
          </CardHeader>
          <CardContent className="space-y-4">
            <div className="space-y-1.5">
              <Label htmlFor="client-name">Client Name *</Label>
              <Input
                id="client-name"
                placeholder="e.g. Acme Corp"
                value={name}
                onChange={(e) => setName(e.target.value)}
              />
            </div>

            <div className="grid grid-cols-1 sm:grid-cols-2 gap-4">
              <div className="space-y-1.5">
                <Label htmlFor="client-email">Primary Contact Email (optional)</Label>
                <Input
                  id="client-email"
                  type="email"
                  placeholder="account@acme.com"
                  value={email}
                  onChange={(e) => setEmail(e.target.value)}
                />
              </div>

              <div className="space-y-1.5">
                <Label htmlFor="client-contact">Primary Contact / Phone (optional)</Label>
                <Input
                  id="client-contact"
                  placeholder="Phone, Slack, or contact name"
                  value={contactMethod}
                  onChange={(e) => setContactMethod(e.target.value)}
                />
              </div>
            </div>
          </CardContent>
        </Card>

        <Card className="border-border/60 bg-card/80">
          <CardHeader>
            <CardTitle className="text-lg">Initial Business Unit *</CardTitle>
          </CardHeader>
          <CardContent className="space-y-4">
            <div className="grid grid-cols-1 sm:grid-cols-2 gap-4">
              <div className="space-y-1.5">
                <Label htmlFor="bu-name">Business Unit Name *</Label>
                <Input
                  id="bu-name"
                  placeholder="e.g. General, Engineering, Billing"
                  value={buName}
                  onChange={(e) => setBuName(e.target.value)}
                />
              </div>

              <div className="space-y-1.5">
                <Label htmlFor="bu-slug">Authentik Group Slug *</Label>
                <Input
                  id="bu-slug"
                  placeholder={effectiveSlug || "acme-general"}
                  value={buSlugManual}
                  onChange={(e) => setBuSlugManual(e.target.value)}
                />
              </div>
            </div>

            <div className="rounded-md border border-border/60 bg-muted/30 px-3 py-2 text-xs text-muted-foreground">
              Allowlisted Authentik group name:{" "}
              <code className="font-mono text-foreground">
                bu:{effectiveSlug || "<slug>"}
              </code>
            </div>
          </CardContent>
        </Card>

        <div className="flex justify-end gap-3">
          <Button
            variant="outline"
            type="button"
            onClick={() => router.push("/admin/clients")}
          >
            Cancel
          </Button>
          <Button
            type="button"
            disabled={!isEnabled || saving}
            onClick={createClient}
          >
            {saving ? "Creating..." : "Create Client & Business Unit"}
          </Button>
        </div>
      </div>
    </main>
  );
}

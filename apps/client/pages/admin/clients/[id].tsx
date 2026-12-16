import { toast } from "@/shadcn/hooks/use-toast";
import { Button } from "@/shadcn/ui/button";
import { Card, CardContent, CardHeader, CardTitle } from "@/shadcn/ui/card";
import { Input } from "@/shadcn/ui/input";
import { Label } from "@/shadcn/ui/label";
import { getCookie } from "cookies-next";
import Link from "~lib/router";
import { useRouter } from "~lib/router";
import { useCallback, useEffect, useState } from "react";

function slugify(value: string): string {
  return value
    .trim()
    .toLowerCase()
    .replace(/[^a-z0-9]+/g, "-")
    .replace(/^-+|-+$/g, "");
}

export default function EditClientPage() {
  const router = useRouter();
  const token = getCookie("session");

  const [loading, setLoading] = useState(true);
  const [saving, setSaving] = useState(false);

  const [client, setClient] = useState<any>(null);
  const [groupPrefix, setGroupPrefix] = useState("bu:");
  const [name, setName] = useState("");
  const [email, setEmail] = useState("");
  const [contactMethod, setContactMethod] = useState("");

  // Add BU state
  const [newBuName, setNewBuName] = useState("");
  const [newBuSlug, setNewBuSlug] = useState("");
  const [creatingBu, setCreatingBu] = useState(false);

  // Add Member state per BU
  const [memberEmails, setMemberEmails] = useState<Record<string, string>>({});
  const [memberNames, setMemberNames] = useState<Record<string, string>>({});

  const fetchClient = useCallback(async () => {
    if (!router.query.id) return;
    setLoading(true);
    try {
      const res = await fetch(`/api/v1/client/${router.query.id}`, {
        headers: {
          "Content-Type": "application/json",
          Authorization: `Bearer ${token}`,
        },
      }).then((r) => r.json());

      if (!res?.success || !res.client) {
        toast({
          variant: "destructive",
          title: "Error",
          description: res?.message || "Unable to load client",
        });
        setLoading(false);
        return;
      }

      setClient(res.client);
      if (res.groupPrefix) setGroupPrefix(res.groupPrefix);
      setName(res.client.name || "");
      setEmail(res.client.email || "");
      setContactMethod(res.client.number || res.client.contactName || "");
    } finally {
      setLoading(false);
    }
  }, [router.query.id, token]);

  useEffect(() => {
    fetchClient();
  }, [fetchClient]);

  async function updateClient() {
    if (!client?.id || !name.trim()) return;
    setSaving(true);
    try {
      const res = await fetch(`/api/v1/client/update`, {
        method: "POST",
        headers: {
          "Content-Type": "application/json",
          Authorization: "Bearer " + token,
        },
        body: JSON.stringify({
          id: client.id,
          name: name.trim(),
          email: email.trim(),
          number: contactMethod.trim(),
          contactName: contactMethod.trim(),
        }),
      }).then((r) => r.json());

      if (res.success) {
        toast({ title: "Client updated" });
        fetchClient();
      } else {
        toast({
          variant: "destructive",
          title: "Update failed",
          description: res.message || "Unable to update client.",
        });
      }
    } finally {
      setSaving(false);
    }
  }

  async function createBusinessUnit() {
    if (!client?.id || !newBuName.trim()) return;
    setCreatingBu(true);
    try {
      const slug = slugify(newBuSlug || `${client.name}-${newBuName}`);
      const res = await fetch(
        `/api/v1/clients/${client.id}/business-units`,
        {
          method: "POST",
          headers: {
            "Content-Type": "application/json",
            Authorization: "Bearer " + token,
          },
          body: JSON.stringify({ name: newBuName.trim(), slug }),
        }
      ).then((r) => r.json());

      if (res.success) {
        toast({
          title: "Business Unit created",
          description: `Authentik group: ${groupPrefix}${res.businessUnit.slug}`,
        });
        setNewBuName("");
        setNewBuSlug("");
        fetchClient();
      } else {
        toast({
          variant: "destructive",
          title: "Error",
          description: res.message || "Unable to create Business Unit.",
        });
      }
    } finally {
      setCreatingBu(false);
    }
  }

  async function toggleBuActive(bu: any) {
    const res = await fetch(`/api/v1/business-units/${bu.id}`, {
      method: "PUT",
      headers: {
        "Content-Type": "application/json",
        Authorization: "Bearer " + token,
      },
      body: JSON.stringify({ active: !bu.active }),
    }).then((r) => r.json());

    if (res.success) {
      fetchClient();
    } else {
      toast({
        variant: "destructive",
        title: "Cannot update Business Unit",
        description: res.message || "Update failed.",
      });
    }
  }

  async function deleteBu(bu: any) {
    if (!window.confirm(`Delete Business Unit "${bu.name}"?`)) return;
    const res = await fetch(`/api/v1/business-units/${bu.id}`, {
      method: "DELETE",
      headers: { Authorization: "Bearer " + token },
    }).then((r) => r.json());

    if (res.success) {
      toast({ title: "Business Unit deleted" });
      fetchClient();
    } else {
      toast({
        variant: "destructive",
        title: "Cannot delete Business Unit",
        description: res.message || "Delete failed.",
      });
    }
  }

  async function addMember(buId: string) {
    const memberEmail = (memberEmails[buId] || "").trim();
    const memberName = (memberNames[buId] || "").trim();
    if (!memberEmail) return;

    const res = await fetch(`/api/v1/business-units/${buId}/members`, {
      method: "POST",
      headers: {
        "Content-Type": "application/json",
        Authorization: "Bearer " + token,
      },
      body: JSON.stringify({ email: memberEmail, name: memberName || undefined }),
    }).then((r) => r.json());

    if (res.success) {
      toast({ title: "Member added", description: memberEmail });
      setMemberEmails((prev) => ({ ...prev, [buId]: "" }));
      setMemberNames((prev) => ({ ...prev, [buId]: "" }));
      fetchClient();
    } else {
      toast({
        variant: "destructive",
        title: "Unable to add member",
        description: res.message || "Error adding member.",
      });
    }
  }

  async function removeMember(buId: string, userId: string, source: string) {
    const msg =
      source === "oidc"
        ? "This member is synced from Authentik SSO. Removing them here will be re-synced on their next OIDC login unless removed from the Authentik group. Continue?"
        : "Remove this user from the Business Unit?";
    if (!window.confirm(msg)) return;

    const res = await fetch(
      `/api/v1/business-units/${buId}/members/${userId}`,
      {
        method: "DELETE",
        headers: { Authorization: "Bearer " + token },
      }
    ).then((r) => r.json());

    if (res.success) {
      fetchClient();
    }
  }

  const businessUnits = client?.businessUnits || [];
  const activeBuCount = businessUnits.filter((b: any) => b.active).length;

  return (
    <main className="flex-1">
      <div className="relative max-w-5xl mx-auto px-4 md:px-8 py-10 space-y-6">
        <div className="flex items-center justify-between">
          <div>
            <h1 className="text-3xl font-extrabold text-foreground">
              {client?.name || "Client Details"}
            </h1>
            <p className="mt-1 text-sm text-muted-foreground">
              Manage account details, Business Units, Authentik group mappings, and aligned external users.
            </p>
          </div>
          <Link
            href="/admin/clients"
            className="text-sm text-muted-foreground hover:text-foreground"
          >
            Back to Clients
          </Link>
        </div>

        {loading ? (
          <p className="text-sm text-muted-foreground">Loading client...</p>
        ) : (
          <>
            <Card className="border-border/60 bg-card/80">
              <CardHeader>
                <CardTitle className="text-lg">Client Account</CardTitle>
              </CardHeader>
              <CardContent className="space-y-4">
                <div className="grid grid-cols-1 sm:grid-cols-3 gap-4">
                  <div className="space-y-1.5">
                    <Label htmlFor="client-name">Client Name *</Label>
                    <Input
                      id="client-name"
                      value={name}
                      onChange={(e) => setName(e.target.value)}
                    />
                  </div>
                  <div className="space-y-1.5">
                    <Label htmlFor="client-email">Primary Email (optional)</Label>
                    <Input
                      id="client-email"
                      type="email"
                      value={email}
                      onChange={(e) => setEmail(e.target.value)}
                    />
                  </div>
                  <div className="space-y-1.5">
                    <Label htmlFor="client-contact">Contact / Phone (optional)</Label>
                    <Input
                      id="client-contact"
                      value={contactMethod}
                      onChange={(e) => setContactMethod(e.target.value)}
                    />
                  </div>
                </div>
                <div className="flex justify-end">
                  <Button
                    type="button"
                    disabled={!name.trim() || saving}
                    onClick={updateClient}
                  >
                    {saving ? "Saving..." : "Save Client"}
                  </Button>
                </div>
              </CardContent>
            </Card>

            <Card className="border-border/60 bg-card/80">
              <CardHeader>
                <CardTitle className="text-lg">Business Units</CardTitle>
              </CardHeader>
              <CardContent className="space-y-6">
                <div className="grid grid-cols-1 sm:grid-cols-3 gap-3 items-end rounded-md border border-border/60 bg-muted/20 p-4">
                  <div className="space-y-1.5">
                    <Label htmlFor="new-bu-name">New Business Unit Name</Label>
                    <Input
                      id="new-bu-name"
                      placeholder="e.g. Infrastructure"
                      value={newBuName}
                      onChange={(e) => setNewBuName(e.target.value)}
                    />
                  </div>
                  <div className="space-y-1.5">
                    <Label htmlFor="new-bu-slug">Authentik Slug</Label>
                    <Input
                      id="new-bu-slug"
                      placeholder={
                        slugify(`${client?.name || ""}-${newBuName}`) ||
                        "client-bu"
                      }
                      value={newBuSlug}
                      onChange={(e) => setNewBuSlug(e.target.value)}
                    />
                  </div>
                  <Button
                    type="button"
                    disabled={!newBuName.trim() || creatingBu}
                    onClick={createBusinessUnit}
                  >
                    {creatingBu ? "Adding..." : "Add Business Unit"}
                  </Button>
                </div>

                <div className="space-y-4">
                  {businessUnits.map((bu: any) => {
                    const isLastActive = bu.active && activeBuCount <= 1;
                    return (
                      <div
                        key={bu.id}
                        className="rounded-lg border border-border/70 bg-background/50 p-4 space-y-4"
                      >
                        <div className="flex flex-wrap items-center justify-between gap-3">
                          <div className="space-y-1">
                            <div className="flex items-center gap-2">
                              <h3 className="text-base font-semibold text-foreground">
                                {bu.name}
                              </h3>
                              <span
                                className={`rounded px-2 py-0.5 text-xs font-medium ${
                                  bu.active
                                    ? "bg-emerald-500/15 text-emerald-400"
                                    : "bg-muted text-muted-foreground"
                                }`}
                              >
                                {bu.active ? "Active" : "Inactive"}
                              </span>
                            </div>
                            <div className="flex flex-wrap items-center gap-3 text-xs text-muted-foreground">
                              <span>
                                Authentik group:{" "}
                                <code className="rounded bg-muted px-1.5 py-0.5 font-mono text-foreground">
                                  {groupPrefix}
                                  {bu.slug}
                                </code>
                              </span>
                              <span>{bu._count?.members ?? 0} members</span>
                              <span>{bu._count?.tickets ?? 0} tickets</span>
                            </div>
                          </div>

                          <div className="flex items-center gap-2">
                            <Button
                              type="button"
                              variant="outline"
                              size="sm"
                              disabled={isLastActive}
                              title={
                                isLastActive
                                  ? "Clients must have at least one active Business Unit"
                                  : undefined
                              }
                              onClick={() => toggleBuActive(bu)}
                            >
                              {bu.active ? "Deactivate" : "Activate"}
                            </Button>
                            <Button
                              type="button"
                              variant="outline"
                              size="sm"
                              disabled={isLastActive}
                              title={
                                isLastActive
                                  ? "Clients must have at least one active Business Unit"
                                  : undefined
                              }
                              className="text-destructive border-destructive/40 hover:bg-destructive/10"
                              onClick={() => deleteBu(bu)}
                            >
                              Delete
                            </Button>
                          </div>
                        </div>

                        <div className="border-t border-border/50 pt-3 space-y-3">
                          <p className="text-xs font-semibold uppercase tracking-wide text-muted-foreground">
                            Aligned External Members
                          </p>
                          {(bu.members || []).length === 0 ? (
                            <p className="text-xs text-muted-foreground">
                              No members yet. Users in Authentik group{" "}
                              <code>
                                {groupPrefix}
                                {bu.slug}
                              </code>{" "}
                              are aligned automatically on SSO login, or add one manually below.
                            </p>
                          ) : (
                            <div className="divide-y divide-border/50 rounded-md border border-border/50">
                              {bu.members.map((m: any) => (
                                <div
                                  key={m.user.id}
                                  className="flex items-center justify-between px-3 py-2 text-sm"
                                >
                                  <div className="flex items-center gap-2">
                                    <span className="font-medium text-foreground">
                                      {m.user.name}
                                    </span>
                                    <span className="text-xs text-muted-foreground">
                                      {m.user.email}
                                    </span>
                                    <span className="rounded bg-muted px-1.5 py-0.5 text-[11px] text-muted-foreground">
                                      {m.source === "oidc"
                                        ? "Authentik SSO"
                                        : "Manual"}
                                    </span>
                                  </div>
                                  <button
                                    type="button"
                                    className="text-xs text-destructive hover:underline"
                                    onClick={() =>
                                      removeMember(bu.id, m.user.id, m.source)
                                    }
                                  >
                                    Remove
                                  </button>
                                </div>
                              ))}
                            </div>
                          )}

                          <div className="grid grid-cols-1 sm:grid-cols-3 gap-2">
                            <Input
                              type="email"
                              placeholder="user@customer.com"
                              value={memberEmails[bu.id] || ""}
                              onChange={(e) =>
                                setMemberEmails((prev) => ({
                                  ...prev,
                                  [bu.id]: e.target.value,
                                }))
                              }
                            />
                            <Input
                              placeholder="Display name (optional)"
                              value={memberNames[bu.id] || ""}
                              onChange={(e) =>
                                setMemberNames((prev) => ({
                                  ...prev,
                                  [bu.id]: e.target.value,
                                }))
                              }
                            />
                            <Button
                              type="button"
                              variant="outline"
                              size="sm"
                              disabled={!(memberEmails[bu.id] || "").trim()}
                              onClick={() => addMember(bu.id)}
                            >
                              Add Manual Member
                            </Button>
                          </div>
                        </div>
                      </div>
                    );
                  })}
                </div>
              </CardContent>
            </Card>
          </>
        )}
      </div>
    </main>
  );
}

import React, { useState } from "react";
import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import { v2Json } from "../../lib/v2-api";
import { Button } from "@/shadcn/ui/button";
import { Card, CardContent, CardHeader, CardTitle } from "@/shadcn/ui/card";

export default function AdminPlatformPage() {
  const qc = useQueryClient();
  const [siteName, setSiteName] = useState("");
  const [cnameTarget, setCnameTarget] = useState("");
  const [channel, setChannel] = useState("email");
  const [provider, setProvider] = useState("sendgrid");
  const [displayName, setDisplayName] = useState("SendGrid");

  const { data: platform, isLoading } = useQuery<any>({
    queryKey: ["admin-platform"],
    queryFn: async () => {
      const data = await v2Json("/api/v2/admin/platform");
      setSiteName(data?.defaultBrand?.siteName || "");
      setCnameTarget(data?.cnameTarget || "");
      return data;
    },
  });

  const { data: connectorsData } = useQuery<{ items: any[] }>({
    queryKey: ["admin-connectors"],
    queryFn: () => v2Json("/api/v2/admin/connectors"),
  });

  const { data: domainsData } = useQuery<{ items: any[] }>({
    queryKey: ["admin-domains"],
    queryFn: () => v2Json("/api/v2/tenancy/domains"),
  });

  const { data: outboxData } = useQuery<{ items: any[] }>({
    queryKey: ["admin-outbox"],
    queryFn: () => v2Json("/api/v2/integrations/outbox"),
  });

  const savePlatform = useMutation({
    mutationFn: () =>
      v2Json("/api/v2/admin/platform", {
        method: "PATCH",
        body: JSON.stringify({
          cnameTarget,
          defaultBrand: { siteName },
        }),
      }),
    onSuccess: () => qc.invalidateQueries({ queryKey: ["admin-platform"] }),
  });

  const addConnector = useMutation({
    mutationFn: () =>
      v2Json("/api/v2/admin/connectors", {
        method: "POST",
        body: JSON.stringify({
          channel,
          provider,
          displayName,
          enabled: true,
        }),
      }),
    onSuccess: () => qc.invalidateQueries({ queryKey: ["admin-connectors"] }),
  });

  const deleteConnector = useMutation({
    mutationFn: (id: string) =>
      v2Json(`/api/v2/admin/connectors/${encodeURIComponent(id)}`, {
        method: "DELETE",
      }),
    onSuccess: () => qc.invalidateQueries({ queryKey: ["admin-connectors"] }),
  });

  if (isLoading) {
    return <div className="p-6 text-sm text-muted-foreground">Loading platform configuration...</div>;
  }

  return (
    <div className="p-6 space-y-6 max-w-5xl">
      <div>
        <h1 className="text-2xl font-bold" data-testid="admin-platform-heading">
          Platform Control Plane
        </h1>
        <p className="text-sm text-muted-foreground">
          Global fallback branding, CNAME target, approved outbound connectors, custom domains, and outbox queue.
        </p>
      </div>

      <Card>
        <CardHeader>
          <CardTitle>Global Platform Defaults</CardTitle>
        </CardHeader>
        <CardContent className="space-y-4">
          <div className="grid sm:grid-cols-2 gap-4">
            <label className="text-sm space-y-1">
              <span className="font-medium">Default Site Name</span>
              <input
                value={siteName}
                onChange={(e) => setSiteName(e.target.value)}
                data-testid="platform-site-name"
                className="w-full rounded-md border bg-background px-3 py-2 text-sm"
              />
            </label>
            <label className="text-sm space-y-1">
              <span className="font-medium">CNAME Target</span>
              <input
                value={cnameTarget}
                onChange={(e) => setCnameTarget(e.target.value)}
                data-testid="platform-cname-target"
                className="w-full rounded-md border bg-background px-3 py-2 text-sm"
              />
            </label>
          </div>
          <div className="text-xs text-muted-foreground">
            Auth mode: Authentik SSO (local passwords permanently disabled:{" "}
            <code>{String(platform?.infrastructure?.localLoginEnabled === false)}</code>)
          </div>
          <Button
            onClick={() => savePlatform.mutate()}
            disabled={savePlatform.isPending}
            data-testid="save-platform-btn"
          >
            {savePlatform.isPending ? "Saving..." : "Save Platform Defaults"}
          </Button>
        </CardContent>
      </Card>

      <Card>
        <CardHeader>
          <CardTitle>Approved Outbound Connectors ({connectorsData?.items?.length || 0})</CardTitle>
        </CardHeader>
        <CardContent className="space-y-4">
          <div className="grid sm:grid-cols-4 gap-2">
            <input
              value={channel}
              onChange={(e) => setChannel(e.target.value)}
              placeholder="channel (email, sms...)"
              className="rounded-md border bg-background px-3 py-2 text-sm"
            />
            <input
              value={provider}
              onChange={(e) => setProvider(e.target.value)}
              placeholder="provider (sendgrid...)"
              className="rounded-md border bg-background px-3 py-2 text-sm"
            />
            <input
              value={displayName}
              onChange={(e) => setDisplayName(e.target.value)}
              placeholder="Display Name"
              className="rounded-md border bg-background px-3 py-2 text-sm"
            />
            <Button onClick={() => addConnector.mutate()} disabled={addConnector.isPending}>
              Approve Connector
            </Button>
          </div>
          <div className="divide-y rounded-md border">
            {(connectorsData?.items || []).map((c) => (
              <div key={c.id} className="flex items-center justify-between p-3 text-sm">
                <div>
                  <span className="font-medium">{c.displayName}</span>{" "}
                  <span className="text-muted-foreground">
                    ({c.channel} / {c.provider})
                  </span>
                </div>
                <Button
                  size="sm"
                  variant="ghost"
                  onClick={() => deleteConnector.mutate(c.id)}
                >
                  Remove
                </Button>
              </div>
            ))}
          </div>
        </CardContent>
      </Card>

      <div className="grid sm:grid-cols-2 gap-4">
        <Card>
          <CardHeader>
            <CardTitle>Custom Domains ({domainsData?.items?.length || 0})</CardTitle>
          </CardHeader>
          <CardContent className="space-y-2 text-sm">
            {(domainsData?.items || []).map((d) => (
              <div key={d.id} className="flex items-center justify-between border-b pb-2">
                <span>{d.hostname}</span>
                <span className="text-xs rounded bg-muted px-2 py-0.5">{d.status}</span>
              </div>
            ))}
          </CardContent>
        </Card>

        <Card>
          <CardHeader>
            <CardTitle>Outbound Message Outbox ({outboxData?.items?.length || 0})</CardTitle>
          </CardHeader>
          <CardContent className="space-y-2 text-sm">
            {(outboxData?.items || []).slice(0, 10).map((m) => (
              <div key={m.id} className="flex items-center justify-between border-b pb-2">
                <span>
                  {m.channel}: {m.recipient}
                </span>
                <span className="text-xs rounded bg-muted px-2 py-0.5">{m.status}</span>
              </div>
            ))}
          </CardContent>
        </Card>
      </div>
    </div>
  );
}

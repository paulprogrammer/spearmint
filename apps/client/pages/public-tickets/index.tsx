import React, { useMemo, useState } from "react";
import { Link } from "react-router-dom";
import { useQuery } from "@tanstack/react-query";
import { useBrand } from "../../store/brand";
import { useOptionalSession } from "../../lib/use-optional-session";

interface PublicTicketSummary {
  id: string;
  number: number;
  title: string;
  detail?: string | null;
  priority: string;
  isComplete: boolean;
  businessUnit?: { id: string; name: string; slug: string } | null;
  createdAt: string;
  updatedAt: string;
}

export default function PublicTicketsPage() {
  const { resolved } = useBrand();
  const { user } = useOptionalSession();
  const [search, setSearch] = useState("");
  const [statusFilter, setStatusFilter] = useState<"all" | "open" | "closed">("all");

  const { data, isLoading, error } = useQuery<{ items: PublicTicketSummary[] }>({
    queryKey: ["public-tickets", resolved.hostname],
    queryFn: async () => {
      const res = await fetch("/api/v2/tickets/public");
      if (res.status === 404) {
        return { items: [] };
      }
      if (!res.ok) {
        throw new Error(`Failed to load public tickets (${res.status})`);
      }
      return res.json();
    },
  });

  const items = data?.items || [];
  const filtered = useMemo(() => {
    const q = search.trim().toLowerCase();
    return items.filter((t) => {
      if (statusFilter === "open" && t.isComplete) return false;
      if (statusFilter === "closed" && !t.isComplete) return false;
      if (!q) return true;
      return (
        t.title.toLowerCase().includes(q) ||
        (t.detail || "").toLowerCase().includes(q) ||
        String(t.number).includes(q)
      );
    });
  }, [items, search, statusFilter]);

  return (
    <div className="min-h-screen bg-background text-foreground">
      <header
        className="border-b px-6 py-8"
        style={{ borderTop: `4px solid ${resolved.brand.primaryColor}` }}
      >
        <div className="mx-auto max-w-4xl flex flex-col gap-4">
          <div className="flex items-center justify-between gap-4">
            <span className="text-lg font-semibold">{resolved.brand.siteName}</span>
            <nav className="flex items-center gap-4 text-sm">
              <Link to="/kb" className="text-muted-foreground hover:underline">
                Knowledge Base
              </Link>
              <Link to="/public-tickets" className="font-medium underline">
                Public Tickets
              </Link>
              {user ? (
                <>
                  <Link
                    to={user.isExternal ? "/portal" : "/"}
                    className="text-muted-foreground hover:underline"
                  >
                    Dashboard
                  </Link>
                  <Link
                    to={user.isExternal ? "/portal/new" : "/new"}
                    className="rounded-md px-3 py-1.5 text-white font-medium"
                    style={{ backgroundColor: resolved.brand.primaryColor }}
                    data-testid="submit-ticket-btn"
                  >
                    Submit Ticket
                  </Link>
                </>
              ) : (
                <Link
                  to="/auth/login"
                  className="rounded-md px-3 py-1.5 text-white font-medium"
                  style={{ backgroundColor: resolved.brand.primaryColor }}
                >
                  Sign In to Submit
                </Link>
              )}
            </nav>
          </div>
          <div>
            <h1 className="text-2xl font-bold tracking-tight">Public Support Tickets</h1>
            <p className="mt-1 text-sm text-muted-foreground">
              Browse publicly shared issues and updates. Creating a ticket requires an account.
            </p>
          </div>
          <div className="flex flex-col sm:flex-row gap-2">
            <input
              type="search"
              value={search}
              onChange={(e) => setSearch(e.target.value)}
              placeholder="Search public tickets..."
              data-testid="public-tickets-search"
              className="flex-1 rounded-md border bg-background px-3 py-2 text-sm"
            />
            <select
              value={statusFilter}
              onChange={(e) => setStatusFilter(e.target.value as any)}
              className="rounded-md border bg-background px-3 py-2 text-sm"
            >
              <option value="all">All statuses</option>
              <option value="open">Open</option>
              <option value="closed">Closed</option>
            </select>
          </div>
        </div>
      </header>

      <main className="mx-auto max-w-4xl px-6 py-8">
        {isLoading ? (
          <p className="text-sm text-muted-foreground">Loading tickets...</p>
        ) : error ? (
          <p className="text-sm text-red-600">{(error as Error).message}</p>
        ) : filtered.length === 0 ? (
          <div className="rounded-lg border p-6 text-center text-sm text-muted-foreground">
            No public tickets available for this tenant.
          </div>
        ) : (
          <div className="grid gap-3">
            {filtered.map((t) => (
              <Link
                key={t.id}
                to={`/public-tickets/${encodeURIComponent(t.id)}`}
                data-testid={`public-ticket-${t.id}`}
                className="block rounded-lg border p-4 hover:border-primary transition-colors"
              >
                <div className="flex items-center justify-between gap-2">
                  <h2 className="font-semibold">
                    #{t.number} {t.title}
                  </h2>
                  <span className="rounded-full bg-muted px-2.5 py-0.5 text-xs">
                    {t.isComplete ? "Closed" : "Open"} &middot; {t.priority}
                  </span>
                </div>
                {t.detail && (
                  <p className="mt-1 text-sm text-muted-foreground line-clamp-2">
                    {t.detail}
                  </p>
                )}
              </Link>
            ))}
          </div>
        )}
      </main>
    </div>
  );
}

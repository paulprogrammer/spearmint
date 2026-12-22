import React from "react";
import { Link, useParams } from "react-router-dom";
import { useQuery } from "@tanstack/react-query";
import { useBrand } from "../../store/brand";

interface PublicTicketDetail {
  id: string;
  number: number;
  title: string;
  detail?: string | null;
  priority: string;
  isComplete: boolean;
  businessUnit?: { id: string; name: string; slug: string } | null;
  comments?: { id: string; text: string; authorName: string; createdAt: string }[];
  createdAt: string;
  updatedAt: string;
}

export default function PublicTicketDetailPage() {
  const { id } = useParams();
  const { resolved } = useBrand();

  const { data: ticket, isLoading, error } = useQuery<PublicTicketDetail>({
    queryKey: ["public-ticket-detail", id],
    enabled: Boolean(id),
    queryFn: async () => {
      const res = await fetch(
        `/api/v2/tickets/public/${encodeURIComponent(id || "")}`
      );
      if (res.status === 404) {
        throw new Error("Public ticket not found");
      }
      if (!res.ok) {
        throw new Error(`Failed to load ticket (${res.status})`);
      }
      return res.json();
    },
  });

  return (
    <div className="min-h-screen bg-background text-foreground">
      <header
        className="border-b px-6 py-4"
        style={{ borderTop: `4px solid ${resolved.brand.primaryColor}` }}
      >
        <div className="mx-auto max-w-3xl flex items-center justify-between">
          <Link to="/public-tickets" className="text-sm text-muted-foreground hover:underline">
            &larr; Back to Public Tickets
          </Link>
          <Link to="/kb" className="text-sm text-muted-foreground hover:underline">
            Knowledge Base
          </Link>
        </div>
      </header>

      <main className="mx-auto max-w-3xl px-6 py-8">
        {isLoading ? (
          <p className="text-sm text-muted-foreground">Loading ticket...</p>
        ) : error || !ticket ? (
          <div className="rounded-lg border p-6 text-center text-sm text-red-600">
            {(error as Error)?.message || "Public ticket not found"}
          </div>
        ) : (
          <div className="space-y-6">
            <div>
              <div className="flex items-center gap-2 text-xs text-muted-foreground">
                <span>#{ticket.number}</span>
                <span>&middot;</span>
                <span>{ticket.isComplete ? "Closed" : "Open"}</span>
                <span>&middot;</span>
                <span>Priority: {ticket.priority}</span>
              </div>
              <h1 className="mt-1 text-2xl font-bold" data-testid="public-ticket-title">
                {ticket.title}
              </h1>
              {ticket.detail && (
                <p className="mt-3 whitespace-pre-wrap text-sm">{ticket.detail}</p>
              )}
            </div>

            <section className="space-y-3 border-t pt-4">
              <h2 className="text-sm font-semibold uppercase tracking-wide text-muted-foreground">
                Public Updates ({ticket.comments?.length || 0})
              </h2>
              {(!ticket.comments || ticket.comments.length === 0) ? (
                <p className="text-sm text-muted-foreground">No public updates yet.</p>
              ) : (
                ticket.comments.map((c) => (
                  <div key={c.id} className="rounded-md border p-3 text-sm">
                    <div className="flex items-center justify-between text-xs text-muted-foreground">
                      <span className="font-medium text-foreground">{c.authorName}</span>
                      <span>{new Date(c.createdAt).toLocaleString()}</span>
                    </div>
                    <p className="mt-1 whitespace-pre-wrap">{c.text}</p>
                  </div>
                ))
              )}
            </section>
          </div>
        )}
      </main>
    </div>
  );
}

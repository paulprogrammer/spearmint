import React, { useMemo, useState } from "react";
import { Link } from "react-router-dom";
import { useQuery } from "@tanstack/react-query";
import { useBrand } from "../../store/brand";
import { useOptionalSession } from "../../lib/use-optional-session";

interface PublicArticle {
  id: string;
  clientId: string;
  clientName?: string;
  title: string;
  slug: string;
  body: string;
  published: boolean;
  tags?: string[];
  createdAt: string;
  updatedAt: string;
}

export default function PublicKnowledgeBasePage() {
  const { resolved } = useBrand();
  const { user } = useOptionalSession();
  const [search, setSearch] = useState("");
  const [selectedTag, setSelectedTag] = useState<string>("");

  const { data, isLoading, error } = useQuery<{ items: PublicArticle[] }>({
    queryKey: ["public-kb-articles", resolved.hostname],
    queryFn: async () => {
      const res = await fetch("/api/v2/knowledge/public/articles");
      if (res.status === 404) {
        return { items: [] };
      }
      if (!res.ok) {
        throw new Error(`Failed to load knowledge base (${res.status})`);
      }
      return res.json();
    },
  });

  const items = data?.items || [];
  const allTags = useMemo(() => {
    const s = new Set<string>();
    items.forEach((a) => (a.tags || []).forEach((t) => s.add(t)));
    return Array.from(s).sort();
  }, [items]);

  const filtered = useMemo(() => {
    const q = search.trim().toLowerCase();
    return items.filter((a) => {
      if (selectedTag && !(a.tags || []).includes(selectedTag)) return false;
      if (!q) return true;
      return (
        a.title.toLowerCase().includes(q) ||
        a.body.toLowerCase().includes(q) ||
        (a.tags || []).some((t) => t.toLowerCase().includes(q))
      );
    });
  }, [items, search, selectedTag]);

  return (
    <div className="min-h-screen bg-background text-foreground">
      <header
        className="border-b px-6 py-8"
        style={{ borderTop: `4px solid ${resolved.brand.primaryColor}` }}
      >
        <div className="mx-auto max-w-4xl flex flex-col gap-4">
          <div className="flex items-center justify-between gap-4">
            <div className="flex items-center gap-3">
              {resolved.brand.logoUrl ? (
                <img
                  src={resolved.brand.logoUrl}
                  alt={resolved.brand.siteName}
                  className="h-8 w-auto"
                />
              ) : null}
              <span className="text-lg font-semibold" data-testid="brand-site-name">
                {resolved.brand.siteName}
              </span>
            </div>
            <nav className="flex items-center gap-4 text-sm">
              <Link to="/kb" className="font-medium underline">
                Knowledge Base
              </Link>
              <Link to="/public-tickets" className="text-muted-foreground hover:underline">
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
                    data-testid="kb-submit-ticket-btn"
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
                  Sign In
                </Link>
              )}
            </nav>
          </div>
          <div>
            <h1 className="text-3xl font-bold tracking-tight" data-testid="kb-hero-title">
              {resolved.brand.title}
            </h1>
            <p className="mt-1 text-muted-foreground">{resolved.brand.subtitle}</p>
          </div>
          <div className="flex flex-col sm:flex-row gap-2">
            <input
              type="search"
              value={search}
              onChange={(e) => setSearch(e.target.value)}
              placeholder="Search articles..."
              data-testid="kb-search-input"
              className="flex-1 rounded-md border bg-background px-3 py-2 text-sm"
            />
            {allTags.length > 0 && (
              <select
                value={selectedTag}
                onChange={(e) => setSelectedTag(e.target.value)}
                className="rounded-md border bg-background px-3 py-2 text-sm"
              >
                <option value="">All topics</option>
                {allTags.map((t) => (
                  <option key={t} value={t}>
                    {t}
                  </option>
                ))}
              </select>
            )}
          </div>
        </div>
      </header>

      <main className="mx-auto max-w-4xl px-6 py-8">
        {isLoading ? (
          <p className="text-sm text-muted-foreground">Loading articles...</p>
        ) : error ? (
          <p className="text-sm text-red-600">{(error as Error).message}</p>
        ) : !resolved.matchedDomain && items.length === 0 ? (
          <div className="rounded-lg border p-6 text-center text-sm text-muted-foreground">
            No tenant knowledge base is bound to this hostname.
          </div>
        ) : filtered.length === 0 ? (
          <div className="rounded-lg border p-6 text-center text-sm text-muted-foreground">
            No matching articles found.
          </div>
        ) : (
          <div className="grid gap-4">
            {filtered.map((article) => (
              <Link
                key={article.id}
                to={`/kb/${encodeURIComponent(article.slug)}`}
                data-testid={`kb-article-${article.slug}`}
                className="block rounded-lg border p-5 hover:border-primary transition-colors"
              >
                <h2 className="text-lg font-semibold">{article.title}</h2>
                <p className="mt-1 text-sm text-muted-foreground line-clamp-2">
                  {article.body}
                </p>
                {article.tags && article.tags.length > 0 && (
                  <div className="mt-3 flex flex-wrap gap-1.5">
                    {article.tags.map((tag) => (
                      <span
                        key={tag}
                        className="rounded-full bg-muted px-2.5 py-0.5 text-xs"
                      >
                        {tag}
                      </span>
                    ))}
                  </div>
                )}
              </Link>
            ))}
          </div>
        )}
      </main>
    </div>
  );
}

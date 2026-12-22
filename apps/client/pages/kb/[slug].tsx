import React from "react";
import { Link, useParams } from "react-router-dom";
import { useQuery } from "@tanstack/react-query";
import { useBrand } from "../../store/brand";

interface PublicArticle {
  id: string;
  title: string;
  slug: string;
  body: string;
  tags?: string[];
  updatedAt: string;
}

export default function PublicKnowledgeBaseArticlePage() {
  const { slug } = useParams();
  const { resolved } = useBrand();

  const { data: article, isLoading, error } = useQuery<PublicArticle>({
    queryKey: ["public-kb-article", slug],
    enabled: Boolean(slug),
    queryFn: async () => {
      const res = await fetch(
        `/api/v2/knowledge/public/articles/${encodeURIComponent(slug || "")}`
      );
      if (res.status === 404) {
        throw new Error("Article not found");
      }
      if (!res.ok) {
        throw new Error(`Failed to load article (${res.status})`);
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
          <Link to="/kb" className="text-sm text-muted-foreground hover:underline">
            &larr; Back to {resolved.brand.siteName}
          </Link>
          <Link to="/public-tickets" className="text-sm text-muted-foreground hover:underline">
            Public Tickets
          </Link>
        </div>
      </header>

      <main className="mx-auto max-w-3xl px-6 py-8">
        {isLoading ? (
          <p className="text-sm text-muted-foreground">Loading article...</p>
        ) : error || !article ? (
          <div className="rounded-lg border p-6 text-center text-sm text-red-600">
            {(error as Error)?.message || "Article not found"}
          </div>
        ) : (
          <article className="space-y-4">
            <h1 className="text-3xl font-bold" data-testid="kb-article-title">
              {article.title}
            </h1>
            {article.tags && article.tags.length > 0 && (
              <div className="flex flex-wrap gap-1.5">
                {article.tags.map((tag) => (
                  <span key={tag} className="rounded-full bg-muted px-2.5 py-0.5 text-xs">
                    {tag}
                  </span>
                ))}
              </div>
            )}
            <div
              className="prose dark:prose-invert max-w-none whitespace-pre-wrap pt-2"
              data-testid="kb-article-body"
            >
              {article.body}
            </div>
          </article>
        )}
      </main>
    </div>
  );
}

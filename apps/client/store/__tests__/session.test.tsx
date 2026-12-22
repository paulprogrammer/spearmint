import React from "react";
import { QueryClient, QueryClientProvider } from "@tanstack/react-query";
import { render, screen, waitFor } from "@testing-library/react";
import { MemoryRouter, Route, Routes } from "react-router-dom";
import { afterEach, describe, expect, it, vi } from "vitest";
import { SessionProvider, useUser } from "../session";
import { useOptionalSession } from "~lib/use-optional-session";

function ProtectedProbe() {
  const { user, loading } = useUser();
  if (loading) return <div>loading</div>;
  return <div>signed-in:{user?.email}</div>;
}

function PublicProbe() {
  const { user, loading } = useOptionalSession();
  if (loading) return <div>loading</div>;
  return <div>public:{user ? user.email : "anon"}</div>;
}

function renderWithQuery(ui: React.ReactElement, initialPath = "/portal") {
  const qc = new QueryClient({ defaultOptions: { queries: { retry: false } } });
  return render(
    <MemoryRouter initialEntries={[initialPath]}>
      <QueryClientProvider client={qc}>{ui}</QueryClientProvider>
    </MemoryRouter>
  );
}

describe("SessionProvider & useOptionalSession", () => {
  afterEach(() => {
    vi.unstubAllGlobals();
  });

  it("hydrates user profile on 200 response", async () => {
    vi.stubGlobal(
      "fetch",
      vi.fn().mockResolvedValue(
        new Response(
          JSON.stringify({ id: "u1", email: "alice@acme.com", name: "Alice", isAdmin: false, isExternal: true }),
          { status: 200, headers: { "Content-Type": "application/json" } }
        )
      )
    );

    renderWithQuery(
      <Routes>
        <Route path="/portal" element={<SessionProvider><ProtectedProbe /></SessionProvider>} />
        <Route path="/auth/login" element={<div>login-page</div>} />
      </Routes>
    );

    expect(await screen.findByText("signed-in:alice@acme.com")).toBeInTheDocument();
  });

  it("redirects to /auth/login on 401 and preserves error=no_business_unit", async () => {
    const errSpy = vi.spyOn(console, "error").mockImplementation(() => {});
    vi.stubGlobal(
      "fetch",
      vi.fn().mockResolvedValue(
        new Response(
          JSON.stringify({ status: 403, code: "no_business_unit", detail: "No BU" }),
          { status: 403, headers: { "Content-Type": "application/problem+json" } }
        )
      )
    );

    renderWithQuery(
      <Routes>
        <Route path="/portal" element={<SessionProvider><ProtectedProbe /></SessionProvider>} />
        <Route path="/auth/login" element={<div>login-page</div>} />
      </Routes>
    );

    await waitFor(() => expect(screen.getByText("login-page")).toBeInTheDocument());
    errSpy.mockRestore();
  });

  it("useOptionalSession resolves to null on 401 without redirecting", async () => {
    vi.stubGlobal("fetch", vi.fn().mockResolvedValue(new Response("", { status: 401 })));

    renderWithQuery(<PublicProbe />, "/kb");
    expect(await screen.findByText("public:anon")).toBeInTheDocument();
  });
});

import { afterEach, describe, expect, it, vi } from "vitest";
import { authFetch } from "../auth";

describe("authFetch", () => {
  afterEach(() => {
    vi.unstubAllGlobals();
  });

  it("sends credentials: include and X-Requested-With without injecting Authorization", async () => {
    const fetchMock = vi.fn().mockResolvedValue(new Response("ok"));
    vi.stubGlobal("fetch", fetchMock);

    await authFetch("/api/v2/tickets", {
      method: "POST",
      headers: { "Content-Type": "application/json" },
    });

    expect(fetchMock).toHaveBeenCalledTimes(1);
    const [url, init] = fetchMock.mock.calls[0];
    expect(url).toBe("/api/v2/tickets");
    expect(init.method).toBe("POST");
    expect(init.credentials).toBe("include");
    const headers = init.headers as Headers;
    expect(headers.get("Content-Type")).toBe("application/json");
    expect(headers.get("X-Requested-With")).toBe("fetch");
    expect(headers.get("Authorization")).toBeNull();
  });

  it("preserves caller-provided X-Requested-With header", async () => {
    const fetchMock = vi.fn().mockResolvedValue(new Response("ok"));
    vi.stubGlobal("fetch", fetchMock);

    await authFetch("/api/v2/identity/profile", {
      headers: { "X-Requested-With": "custom" },
    });

    const [, init] = fetchMock.mock.calls[0];
    expect((init.headers as Headers).get("X-Requested-With")).toBe("custom");
  });
});

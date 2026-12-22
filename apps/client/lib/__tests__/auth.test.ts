import { afterEach, beforeEach, describe, expect, it, vi } from "vitest";
import {
  authFetch,
  authHeaders,
  clearSessionToken,
  getSessionToken,
  setSessionToken,
} from "../auth";

describe("auth", () => {
  let store: Map<string, string>;
  let cookieJar: string;

  beforeEach(() => {
    store = new Map();
    cookieJar = "";
    vi.stubGlobal("window", {
      localStorage: {
        getItem: (k: string) => store.get(k) ?? null,
        setItem: (k: string, v: string) => {
          store.set(k, v);
        },
        removeItem: (k: string) => {
          store.delete(k);
        },
      },
    });
    vi.stubGlobal("document", {
      get cookie() {
        return cookieJar;
      },
      set cookie(val: string) {
        if (val.includes("max-age=0")) {
          cookieJar = "";
        } else {
          cookieJar = val.split(";")[0];
        }
      },
    });
  });

  afterEach(() => {
    vi.unstubAllGlobals();
  });

  it("writes, reads, and clears session token across storage and cookie", () => {
    expect(getSessionToken()).toBeNull();

    setSessionToken("tok_123");
    expect(getSessionToken()).toBe("tok_123");
    expect(cookieJar).toBe("session=tok_123");

    // Falls back to cookie if localStorage is empty
    store.clear();
    expect(getSessionToken()).toBe("tok_123");

    clearSessionToken();
    expect(getSessionToken()).toBeNull();
    expect(cookieJar).toBe("");
  });

  it("injects Bearer header without overwriting an explicit Authorization header", () => {
    setSessionToken("tok_abc");
    expect(authHeaders({ "X-Test": "1" })).toEqual({
      "X-Test": "1",
      Authorization: "Bearer tok_abc",
    });
    expect(authHeaders({ Authorization: "Bearer custom" })).toEqual({
      Authorization: "Bearer custom",
    });
  });

  it("passes credentials: include and merged headers to fetch", async () => {
    setSessionToken("tok_xyz");
    const fetchMock = vi.fn().mockResolvedValue(new Response("ok"));
    vi.stubGlobal("fetch", fetchMock);

    await authFetch("/api/v2/tickets", { method: "POST", headers: { "Content-Type": "application/json" } });

    expect(fetchMock).toHaveBeenCalledWith("/api/v2/tickets", {
      method: "POST",
      credentials: "include",
      headers: {
        "Content-Type": "application/json",
        Authorization: "Bearer tok_xyz",
      },
    });
  });
});

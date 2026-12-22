/**
 * Single owner of client-side session state and authenticated HTTP.
 *
 * - Token storage (localStorage + `session` cookie) is private to this module.
 * - All API calls should go through `authFetch` (raw Response) or
 *   `v2Fetch` / `v2Json` in ./v2-api (throws ApiError on non-2xx).
 *
 * Do not read cookies or build `Authorization` headers anywhere else.
 */

const TOKEN_STORAGE_KEY = "spearmint_session_token";
const SESSION_COOKIE = "session";

export function getSessionToken(): string | null {
  if (typeof window !== "undefined") {
    try {
      const stored = window.localStorage.getItem(TOKEN_STORAGE_KEY);
      if (stored) return stored;
    } catch {
      // storage unavailable (private mode / blocked); fall back to cookie
    }
  }
  if (typeof document === "undefined") return null;
  const match = document.cookie.match(
    new RegExp(`(?:^|;\\s*)${SESSION_COOKIE}=([^;]*)`)
  );
  return match ? decodeURIComponent(match[1]) : null;
}

export function setSessionToken(token: string, maxAgeSeconds = 86400): void {
  if (typeof window !== "undefined") {
    try {
      window.localStorage.setItem(TOKEN_STORAGE_KEY, token);
    } catch {
      // storage unavailable; cookie below still carries the session
    }
  }
  if (typeof document !== "undefined") {
    document.cookie = `${SESSION_COOKIE}=${encodeURIComponent(token)}; path=/; max-age=${maxAgeSeconds}; SameSite=Lax`;
  }
}

export function clearSessionToken(): void {
  if (typeof window !== "undefined") {
    try {
      window.localStorage.removeItem(TOKEN_STORAGE_KEY);
    } catch {
      // nothing to clear
    }
  }
  if (typeof document !== "undefined") {
    document.cookie = `${SESSION_COOKIE}=; path=/; max-age=0; SameSite=Lax`;
  }
}

/** Merge a Bearer header into `extra` when a session token exists. */
export function authHeaders(
  extra: Record<string, string> = {}
): Record<string, string> {
  const headers: Record<string, string> = { ...extra };
  const token = getSessionToken();
  if (token && !headers.Authorization) {
    headers.Authorization = `Bearer ${token}`;
  }
  return headers;
}

/**
 * fetch() with session credentials. Returns the raw Response and does NOT
 * throw on non-2xx; callers keep their own `res.ok` handling.
 */
export function authFetch(
  input: RequestInfo | URL,
  init: RequestInit = {}
): Promise<Response> {
  return fetch(input, {
    ...init,
    credentials: "include",
    headers: authHeaders((init.headers as Record<string, string>) || {}),
  });
}

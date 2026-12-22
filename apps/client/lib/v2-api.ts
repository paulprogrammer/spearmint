const TOKEN_STORAGE_KEY = "spearmint_session_token";

export function getSessionToken(): string | null {
  if (typeof window !== "undefined") {
    try {
      const stored = window.localStorage.getItem(TOKEN_STORAGE_KEY);
      if (stored) return stored;
    } catch {
      // ignore storage errors
    }
  }
  if (typeof document === "undefined") return null;
  const match = document.cookie.match(/(?:^|;\s*)session=([^;]*)/);
  return match ? decodeURIComponent(match[1]) : null;
}

export function setSessionToken(token: string, maxAgeSeconds = 86400): void {
  if (typeof window !== "undefined") {
    try {
      window.localStorage.setItem(TOKEN_STORAGE_KEY, token);
    } catch {
      // ignore storage errors
    }
  }
  if (typeof document !== "undefined") {
    document.cookie = `session=${encodeURIComponent(token)}; path=/; max-age=${maxAgeSeconds}; SameSite=Lax`;
  }
}

export function clearSessionToken(): void {
  if (typeof window !== "undefined") {
    try {
      window.localStorage.removeItem(TOKEN_STORAGE_KEY);
    } catch {
      // ignore storage errors
    }
  }
  if (typeof document !== "undefined") {
    document.cookie = "session=; path=/; max-age=0; SameSite=Lax";
  }
}

export async function logoutSession(): Promise<void> {
  try {
    await v2Fetch("/api/v2/identity/auth/logout", { method: "POST" });
  } catch {
    // Always clear local session even if server logout call fails
  } finally {
    clearSessionToken();
    if (typeof window !== "undefined") {
      window.location.replace("/auth/login");
    }
  }
}

export interface ProblemDetails {
  type?: string;
  title?: string;
  status?: number;
  detail?: string;
  code?: string;
}

export class ApiError extends Error {
  status: number;
  code?: string;
  problem?: ProblemDetails;

  constructor(status: number, message: string, problem?: ProblemDetails) {
    super(message);
    this.name = "ApiError";
    this.status = status;
    this.code = problem?.code;
    this.problem = problem;
  }
}

export function v2AuthHeaders(extra: Record<string, string> = {}): Record<string, string> {
  const headers: Record<string, string> = { ...extra };
  const token = getSessionToken();
  if (token && !headers.Authorization) {
    headers.Authorization = `Bearer ${token}`;
  }
  return headers;
}

export async function v2Fetch(
  path: string,
  init: RequestInit = {}
): Promise<Response> {
  const headers = v2AuthHeaders(
    (init.headers as Record<string, string>) || {}
  );
  const res = await fetch(path, {
    ...init,
    credentials: "include",
    headers,
  });
  if (!res.ok) {
    let problem: ProblemDetails | undefined;
    let message = `Request failed (${res.status})`;
    try {
      const text = await res.text();
      if (text) {
        problem = JSON.parse(text) as ProblemDetails;
        message = problem.detail || problem.title || message;
      }
    } catch {
      // keep default status message
    }
    throw new ApiError(res.status, message, problem);
  }
  return res;
}

export async function v2Json<T = any>(
  path: string,
  init: RequestInit = {}
): Promise<T> {
  const hasBody = init.body !== undefined && !(init.body instanceof FormData);
  const headers: Record<string, string> = {
    ...(hasBody ? { "Content-Type": "application/json" } : {}),
    ...((init.headers as Record<string, string>) || {}),
  };
  const res = await v2Fetch(path, { ...init, headers });
  if (res.status === 204) {
    return undefined as T;
  }
  return (await res.json()) as T;
}

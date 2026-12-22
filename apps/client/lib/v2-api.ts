import {
  authFetch,
  clearSessionToken,
  getSessionToken,
  setSessionToken,
} from "./auth";

// Session handling lives in ./auth. Re-exported for existing imports.
export { clearSessionToken, getSessionToken, setSessionToken };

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

export async function v2Fetch(
  path: string,
  init: RequestInit = {}
): Promise<Response> {
  const res = await authFetch(path, init);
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

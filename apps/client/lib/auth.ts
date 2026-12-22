/**
 * Single owner of authenticated HTTP in the browser.
 *
 * Authentication relies solely on the HttpOnly, Secure, SameSite=Lax `session`
 * cookie issued by the identity service and translated to an upstream Bearer
 * header by the Nginx BFF proxy. JavaScript never reads or stores session JWTs.
 *
 * All authenticated API calls must go through `authFetch` (raw Response) or
 * `v2Fetch` / `v2Json` in ./v2-api (throws ApiError on non-2xx).
 */

/**
 * fetch() with HttpOnly session cookie credentials and a CSRF defense-in-depth
 * header. Returns the raw Response and does NOT throw on non-2xx.
 */
export function authFetch(
  input: RequestInfo | URL,
  init: RequestInit = {}
): Promise<Response> {
  const headers = new Headers(init.headers);
  if (!headers.has("X-Requested-With")) {
    headers.set("X-Requested-With", "fetch");
  }
  return fetch(input, {
    ...init,
    credentials: "include",
    headers,
  });
}

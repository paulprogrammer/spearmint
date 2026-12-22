import { v2Json } from "./v2-api";

/** Shared React Query key + fetcher so every consumer shares one cache entry. */
export const PROFILE_QUERY_KEY = ["identity", "profile"] as const;

/** Profile also carries notifications, so it is refreshed on a modest interval. */
export const PROFILE_REFETCH_MS = 30_000;
export const PROFILE_STALE_MS = 10_000;

export function fetchProfile<T = any>(): Promise<T> {
  return v2Json<T>("/api/v2/identity/profile");
}

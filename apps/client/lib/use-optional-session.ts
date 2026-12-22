import type { components } from "@spearmint/contracts/v2";
import { useQuery } from "@tanstack/react-query";
import { ApiError } from "./v2-api";
import {
  PROFILE_QUERY_KEY,
  PROFILE_STALE_MS,
  fetchProfile,
} from "./profile";

export type OptionalUser = Pick<
  components["schemas"]["UserProfile"],
  "id" | "email" | "name" | "isAdmin" | "isExternal"
>;

/**
 * Session lookup for public pages: never redirects, resolves to `null` when
 * unauthenticated (401/403). Shares the profile cache entry with SessionProvider.
 */
export function useOptionalSession() {
  const { data, isPending } = useQuery({
    queryKey: PROFILE_QUERY_KEY,
    queryFn: async () => {
      try {
        return await fetchProfile<OptionalUser>();
      } catch (err) {
        if (err instanceof ApiError && (err.status === 401 || err.status === 403)) {
          return null;
        }
        throw err;
      }
    },
    retry: false,
    staleTime: PROFILE_STALE_MS,
  });
  const user = data && data.id ? data : null;
  return { user, loading: isPending };
}

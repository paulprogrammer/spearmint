import { useQuery } from "@tanstack/react-query";
import { getSessionToken } from "./auth";
import {
  PROFILE_QUERY_KEY,
  PROFILE_STALE_MS,
  fetchProfile,
} from "./profile";

export interface OptionalUser {
  id: string;
  email: string;
  name: string;
  isAdmin: boolean;
  isExternal: boolean;
}

/**
 * Session lookup for public pages: never redirects, resolves to `null` when
 * there is no token or the profile cannot be loaded. Shares the profile cache
 * entry with SessionProvider.
 */
export function useOptionalSession() {
  const hasToken = Boolean(getSessionToken());
  const { data, isPending } = useQuery({
    queryKey: PROFILE_QUERY_KEY,
    queryFn: () => fetchProfile<OptionalUser>(),
    enabled: hasToken,
    retry: false,
    staleTime: PROFILE_STALE_MS,
  });
  const user = hasToken && data && data.id ? data : null;
  return { user, loading: hasToken ? isPending : false };
}

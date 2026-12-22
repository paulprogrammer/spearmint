import React, { createContext, useCallback, useContext, useEffect, useMemo } from "react";
import { useQuery, useQueryClient } from "@tanstack/react-query";
import { useRouter } from "~lib/router";
import { ApiError, clearSessionToken } from "~lib/v2-api";
import { getSessionToken } from "~lib/auth";
import {
  PROFILE_QUERY_KEY,
  PROFILE_REFETCH_MS,
  PROFILE_STALE_MS,
  fetchProfile,
} from "~lib/profile";

const UserContext = createContext<any>(undefined);

function normalizeProfile(profile: any) {
  if (!profile || !profile.id) return null;
  return {
    ...profile,
    external_user: Boolean(profile.isExternal ?? profile.external_user),
    notifcations: Array.isArray(profile.notifcations) ? profile.notifcations : [],
  };
}

export const SessionProvider = ({ children }: { children: React.ReactNode }) => {
  const router = useRouter();
  const queryClient = useQueryClient();
  const hasToken = Boolean(getSessionToken());

  const { data, error, isPending, refetch } = useQuery({
    queryKey: PROFILE_QUERY_KEY,
    queryFn: fetchProfile,
    enabled: hasToken,
    retry: false,
    staleTime: PROFILE_STALE_MS,
    refetchInterval: PROFILE_REFETCH_MS,
    refetchOnWindowFocus: true,
  });

  const user = useMemo(() => normalizeProfile(data), [data]);

  // Redirect rules: no token, an auth failure, or an empty profile.
  // A transient failure (network blip, 5xx) after a successful load keeps the
  // current user instead of logging them out.
  useEffect(() => {
    if (!hasToken) {
      router.push("/auth/login");
      return;
    }
    if (error) {
      if (error instanceof ApiError && error.code === "no_business_unit") {
        clearSessionToken();
        queryClient.removeQueries({ queryKey: PROFILE_QUERY_KEY });
        router.push("/auth/login?error=no_business_unit");
      } else if (!user || (error instanceof ApiError && (error.status === 401 || error.status === 403))) {
        console.error("Error fetching user profile:", error);
        router.push("/auth/login");
      }
    } else if (data !== undefined && !user) {
      router.push("/auth/login");
    }
  }, [hasToken, error, data, user, router.pathname]);

  const setUser = useCallback(
    (next: any) => queryClient.setQueryData(PROFILE_QUERY_KEY, next),
    [queryClient]
  );
  const fetchUserProfile = useCallback(() => refetch(), [refetch]);

  const loading = hasToken ? isPending : false;

  return (
    <UserContext.Provider value={{ user, setUser, loading, fetchUserProfile }}>
      {children}
    </UserContext.Provider>
  );
};

export const useUser = () => {
  const context = useContext(UserContext);
  if (!context) {
    throw new Error("useUser must be used within a SessionProvider");
  }
  return context;
};

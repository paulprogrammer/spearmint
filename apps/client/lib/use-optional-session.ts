import { useEffect, useState } from "react";
import { getSessionToken } from "./v2-api";

export interface OptionalUser {
  id: string;
  email: string;
  name: string;
  isAdmin: boolean;
  isExternal: boolean;
}

export function useOptionalSession() {
  const [user, setUser] = useState<OptionalUser | null>(null);
  const [loading, setLoading] = useState(true);

  useEffect(() => {
    let cancelled = false;
    const token = getSessionToken();
    if (!token) {
      setUser(null);
      setLoading(false);
      return;
    }
    fetch("/api/v2/identity/profile", {
      credentials: "include",
      headers: { Authorization: `Bearer ${token}` },
    })
      .then(async (res) => {
        if (!res.ok) return null;
        return (await res.json()) as OptionalUser;
      })
      .then((prof) => {
        if (!cancelled) {
          setUser(prof && prof.id ? prof : null);
          setLoading(false);
        }
      })
      .catch(() => {
        if (!cancelled) {
          setUser(null);
          setLoading(false);
        }
      });
    return () => {
      cancelled = true;
    };
  }, []);

  return { user, loading };
}

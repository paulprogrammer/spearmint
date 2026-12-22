// UserContext.js
import { deleteCookie } from "cookies-next";
import { useRouter } from "~lib/router";
import { createContext, useContext, useEffect, useState } from "react";
import { v2Json } from "~lib/v2-api";

const UserContext = createContext();

export const SessionProvider = ({ children }) => {
  const router = useRouter();
  const [user, setUser] = useState(null);
  const [loading, setLoading] = useState(true);

  const fetchUserProfile = async () => {
    try {
      const profile = await v2Json(`/api/v2/identity/profile`);
      if (profile && profile.id) {
        setUser({
          ...profile,
          external_user: Boolean(profile.isExternal ?? profile.external_user),
          notifcations: Array.isArray(profile.notifcations)
            ? profile.notifcations
            : [],
        });
        setLoading(false);
      } else {
        router.push("/auth/login");
      }
    } catch (error) {
      if (error?.code === "no_business_unit") {
        deleteCookie("session", { path: "/" });
        router.push("/auth/login?error=no_business_unit");
      } else {
        console.error("Error fetching user profile:", error);
        router.push("/auth/login");
      }
    } finally {
      setLoading(false);
    }
  };

  useEffect(() => {
    fetchUserProfile();
    const interval = setInterval(fetchUserProfile, 5000);
    return () => clearInterval(interval);
  }, [router.pathname]);

  return (
    <UserContext.Provider value={{ user, setUser, loading, fetchUserProfile }}>
      {children}
    </UserContext.Provider>
  );
};

export const useUser = () => {
  const context = useContext(UserContext);
  if (!context) {
    throw new Error("useUser must be used within a UserProvider");
  }
  return context;
};

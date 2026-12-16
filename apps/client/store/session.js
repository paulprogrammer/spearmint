// UserContext.js
import { deleteCookie, getCookie } from "cookies-next";
import { useRouter } from "~lib/router";
import { createContext, useContext, useEffect, useState } from "react";

const UserContext = createContext();

export const SessionProvider = ({ children }) => {
  const router = useRouter();
  const [user, setUser] = useState(null);
  const [loading, setLoading] = useState(true);

  const fetchUserProfile = async () => {
    const token = getCookie("session");
    try {
      await fetch(`/api/v1/auth/profile`, {
        method: "GET",
        headers: {
          "Content-Type": "application/json",
          Authorization: `Bearer ${token}`,
        },
      })
        .then((res) => res.json())
        .then((res) => {
          if (res.user) {
            setUser(res.user);
            setLoading(false);
          } else if (res.code === "no_business_unit") {
            deleteCookie("session", { path: "/" });
            router.push("/auth/login?error=no_business_unit");
          } else {
            console.error("Failed to fetch user profile");
            router.push("/auth/login");
          }
        });
    } catch (error) {
      console.error("Error fetching user profile:", error);
      router.push("/auth/login");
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

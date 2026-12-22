import { setCookie } from "cookies-next";
import { useRouter } from "~lib/router";
import { useEffect } from "react";

export default function Login() {
  const router = useRouter();

  async function check() {
    // Wait until Next.js has fully hydrated router.query from the URL.
    // Without this, query params are empty on the first render and the
    // callback fires with no code/state, producing a 400 from the API.
    if (!router.isReady) return;
    if (!router.query.code) return;

    try {
      const res = await fetch(`/api/v2/identity/auth/oidc/callback`, {
        method: "POST",
        headers: { "Content-Type": "application/json" },
        body: JSON.stringify({
          code: String(router.query.code),
          state: String(router.query.state ?? ""),
        }),
      });
      const sso = await res.json();

      if (!res.ok || !sso.token) {
        const errorParam =
          sso.code || (res.status >= 500 ? "oidc_error" : "account_not_found");
        router.push(`/auth/login?error=${encodeURIComponent(errorParam)}`);
      } else {
        setandRedirect(
          sso.token,
          Boolean(sso.user?.firstLogin),
          Boolean(sso.user?.isExternal)
        );
      }
    } catch {
      router.push("/auth/login?error=oidc_error");
    }
  }

  function setandRedirect(
    token: string,
    onboarding: boolean,
    isExternal: boolean
  ) {
    setCookie("session", token, { maxAge: 60 * 6 * 24, path: "/" });
    if (isExternal) {
      router.push("/portal");
      return;
    }
    router.push(onboarding ? "/onboarding" : "/");
  }

  useEffect(() => {
    check();
  }, [router.isReady, router.query]);

  return <div></div>;
}
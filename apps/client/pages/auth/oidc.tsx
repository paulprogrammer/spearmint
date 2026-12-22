import { setSessionToken } from "../../lib/v2-api";
import { useRouter } from "~lib/router";
import { useEffect } from "react";

// Prevent React StrictMode double-mount from exchanging the single-use OIDC code twice
const exchangedCodes = new Set<string>();

export default function OidcCallbackPage() {
  const router = useRouter();

  useEffect(() => {
    if (!router.isReady) return;
    const code = router.query.code ? String(router.query.code) : "";
    const state = router.query.state ? String(router.query.state) : "";
    if (!code) return;
    if (exchangedCodes.has(code)) return;
    exchangedCodes.add(code);

    (async () => {
      try {
        const res = await fetch(`/api/v2/identity/auth/oidc/callback`, {
          method: "POST",
          credentials: "include",
          headers: { "Content-Type": "application/json" },
          body: JSON.stringify({ code, state }),
        });
        const sso = await res.json().catch(() => ({}));

        if (!res.ok || !sso.token) {
          const errorParam =
            sso.code || (res.status >= 500 ? "oidc_error" : "account_not_found");
          window.location.replace(
            `/auth/login?error=${encodeURIComponent(errorParam)}`
          );
          return;
        }

        setSessionToken(sso.token);
        const dest = sso.user?.isExternal ? "/portal" : "/";
        window.location.replace(dest);
      } catch {
        window.location.replace("/auth/login?error=oidc_error");
      }
    })();
  }, [router.isReady, router.query.code, router.query.state]);

  return (
    <div className="flex h-screen items-center justify-center text-sm text-muted-foreground">
      Completing sign-in...
    </div>
  );
}

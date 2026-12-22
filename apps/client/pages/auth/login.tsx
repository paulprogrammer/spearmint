import React from "react";
import { Link } from "react-router-dom";
import { useBrand } from "../../store/brand";
import { Button } from "@/shadcn/ui/button";
import {
  Card,
  CardContent,
  CardDescription,
  CardHeader,
  CardTitle,
} from "@/shadcn/ui/card";

export default function LoginPage() {
  const { resolved } = useBrand();
  const oidc = resolved.auth?.oidc;
  const iapEnabled = Boolean(resolved.auth?.iapEnabled);
  const iapLoginUrl = resolved.auth?.iapLoginUrl || "/api/v2/identity/auth/iap/login";

  const handleOidcLogin = () => {
    if (oidc?.authorizationUrl) {
      const target = new URL(oidc.authorizationUrl, window.location.origin);
      if (!target.searchParams.has("redirect_uri")) {
        target.searchParams.set("redirect_uri", `${window.location.origin}/auth/oidc`);
      }
      if (!target.searchParams.has("state")) {
        target.searchParams.set("state", "local");
      }
      window.location.href = target.toString();
      return;
    }
    window.location.href = "/auth/oidc";
  };

  return (
    <div className="min-h-screen flex items-center justify-center bg-background p-6">
      <Card
        className="w-full max-w-md"
        style={{ borderTop: `4px solid ${resolved.brand.primaryColor}` }}
      >
        <CardHeader className="text-center space-y-2">
          {resolved.brand.logoUrl ? (
            <img
              src={resolved.brand.logoUrl}
              alt={resolved.brand.siteName}
              className="mx-auto h-10 w-auto"
            />
          ) : null}
          <CardTitle className="text-2xl" data-testid="login-site-name">
            {resolved.brand.siteName}
          </CardTitle>
          <CardDescription>
            Sign in with your organization&apos;s SSO account to create or manage tickets.
          </CardDescription>
        </CardHeader>
        <CardContent className="space-y-3">
          <Button
            type="button"
            className="w-full"
            onClick={handleOidcLogin}
            data-testid="sso-login-btn"
            style={{ backgroundColor: resolved.brand.primaryColor }}
          >
            {oidc?.buttonLabel || "Sign in with SSO"}
          </Button>

          {iapEnabled && (
            <Button
              type="button"
              variant="outline"
              className="w-full"
              onClick={() => {
                window.location.href = iapLoginUrl;
              }}
              data-testid="iap-login-btn"
            >
              Sign in with Google Cloud IAP (Staff)
            </Button>
          )}

          <div className="pt-4 border-t flex items-center justify-center gap-4 text-xs text-muted-foreground">
            <Link to="/kb" className="hover:underline">
              Browse Knowledge Base
            </Link>
            <span>&middot;</span>
            <Link to="/public-tickets" className="hover:underline">
              Browse Public Tickets
            </Link>
          </div>
        </CardContent>
      </Card>
    </div>
  );
}

import { toast } from "@/shadcn/hooks/use-toast";
import { Button } from "@/shadcn/ui/button";
import { Card, CardContent, CardHeader, CardTitle } from "@/shadcn/ui/card";
import { Input } from "@/shadcn/ui/input";
import { Label } from "@/shadcn/ui/label";
import { setCookie } from "cookies-next";
import Link from "~lib/router";
import { useRouter } from "~lib/router";
import { useEffect, useState } from "react";

export default function Login({}) {
  const router = useRouter();

  const [email, setEmail] = useState("");
  const [password, setPassword] = useState("");
  const [status, setStatus] = useState("idle");
  const [auth, setAuth] = useState("oauth");
  const [url, setUrl] = useState("");
  const [oidcLabel, setOidcLabel] = useState("Sign in with External Account");
  const [localLoginEnabled, setLocalLoginEnabled] = useState<boolean | null>(
    null
  );
  const [iap, setIap] = useState<{
    enabled: boolean;
    loginUrl: string;
    assertionPresent: boolean;
  } | null>(null);

  async function postData() {
    try {
      await fetch(`/api/v1/auth/login`, {
        method: "POST",
        headers: { "Content-Type": "application/json" },
        body: JSON.stringify({ email, password }),
      })
        .then((res) => res.json())
        .then(async (res) => {
          if (res.user) {
            setCookie("session", res.token, { path: "/" });
            if (res.user.external_user) {
              router.push("/portal");
            } else {
              if (res.user.firstLogin) {
                router.push("/onboarding");
              } else {
                router.push("/");
              }
            }
          } else {
            toast({
              variant: "destructive",
              title: "Sign-in Failed",
              description:
                res.message ||
                "There was an error logging in, please try again.",
            });
          }
        });
    } catch (error) {
      console.error(error);
      toast({
        variant: "destructive",
        title: "Database Error",
        description:
          "This is an issue with the database, please check the docker logs or contact support via discord.",
      });
    }
  }

  async function checkAuthMethods() {
    try {
      const res = await fetch(`/api/v1/auth/check`, {
        method: "GET",
        headers: { "Content-Type": "application/json" },
      }).then((r) => r.json());

      if (res.success && res.url) {
        setUrl(res.url);
      }

      if (res.oidcLabel) {
        setOidcLabel(res.oidcLabel);
      }

      setLocalLoginEnabled(res.localLoginEnabled !== false);

      if (res.iap) {
        setIap(res.iap);
        if (res.iap.enabled && res.iap.assertionPresent && !router.query.error) {
          setStatus("loading");
          const iapRes = await fetch(`/api/v1/auth/iap/session`, {
            method: "POST",
            headers: { "Content-Type": "application/json" },
          }).then((r) => r.json());

          if (iapRes.success && iapRes.token) {
            setCookie("session", iapRes.token, { path: "/" });
            router.push(iapRes.onboarding ? "/onboarding" : "/");
            return;
          }
          setStatus("idle");
          toast({
            variant: "destructive",
            title: "SSO Sign-in Failed",
            description:
              iapRes.message || "Unable to complete Barefoot Coders SSO login.",
          });
        }
      }
    } catch (error) {
      console.error("Failed to check auth methods:", error);
      setLocalLoginEnabled(true);
      setStatus("idle");
    }
  }

  useEffect(() => {
    checkAuthMethods();
  }, []);

  useEffect(() => {
    if (router.query.error) {
      const errorCode = String(router.query.error);
      const errorMessages: Record<string, { title: string; description: string }> = {
        domain_not_allowed: {
          title: "Unauthorized Domain",
          description:
            "Only barefootcoders.com accounts can sign in with Barefoot Coders SSO. External users should sign in with email and password.",
        },
        missing_assertion: {
          title: "SSO Header Missing",
          description:
            "No Google Cloud IAP assertion was received. Please try signing in again through Barefoot Coders SSO.",
        },
        invalid_assertion: {
          title: "Invalid SSO Assertion",
          description:
            "Your Google Cloud IAP session could not be verified. Please refresh and try again.",
        },
        iap_misconfigured: {
          title: "SSO Misconfigured",
          description:
            "Google Cloud IAP is enabled on this server without a configured audience. Contact your administrator.",
        },
        iap_disabled: {
          title: "SSO Disabled",
          description: "Google Cloud IAP SSO is not enabled on this server.",
        },
        iap_failed: {
          title: "SSO Sign-in Failed",
          description:
            "Unable to complete Barefoot Coders SSO login. Please try again or contact an administrator.",
        },
        use_iap_sso: {
          title: "Use Barefoot Coders SSO",
          description:
            "Barefoot Coders accounts must sign in using the Barefoot Coders SSO button.",
        },
        oidc_error: {
          title: "External Sign-in Failed",
          description:
            "Unable to complete external SSO sign-in. Please try again or contact support.",
        },
        no_business_unit: {
          title: "Access Denied — No Business Unit Assigned",
          description:
            "Your account is not aligned to an authorized Business Unit. If you signed in through your organization's identity provider, please contact your application support team for additional information.",
        },
      };

      const mapped = errorMessages[errorCode] || {
        title: "Account Error - No Account Found",
        description:
          "It looks like you have tried to use SSO with an account that does not exist. Please try again or contact your admin to get you set up first.",
      };

      toast({
        variant: "destructive",
        title: mapped.title,
        description: mapped.description,
      });
    }
  }, [router]);

  return (
    <div className="min-h-screen bg-background flex flex-col justify-center py-12 sm:px-6 lg:px-8">
      <div className="sm:mx-auto sm:w-full sm:max-w-md">
        <h2 className="mt-6 text-center text-3xl font-extrabold text-foreground">
          Welcome to Pepperminto
        </h2>
      </div>

      <div className="mt-8 sm:mx-auto sm:w-full sm:max-w-md">
        {status === "loading" ? (
          <div className="text-center mr-4">{/* <Loader size={32} /> */}</div>
        ) : (
          <Card className="border-border/60 bg-card/80 shadow-lg backdrop-blur">
            <CardHeader className="space-y-2 text-center">
              <CardTitle className="text-xl text-foreground">
                Sign in to your workspace
              </CardTitle>
              <p className="text-sm text-muted-foreground">
                Use your Pepperminto account to continue.
              </p>
            </CardHeader>
            <CardContent className="space-y-5">
              {router.query.error === "no_business_unit" && (
                <div className="rounded-md border border-destructive/60 bg-destructive/10 p-4 text-sm text-destructive space-y-1">
                  <p className="font-semibold">
                    Access Denied: No Business Unit Assigned
                  </p>
                  <p className="text-xs leading-relaxed">
                    Your account is not aligned to an authorized Business Unit.
                    If you signed in through your organization&apos;s identity
                    provider, please contact your application support team for
                    additional information.
                  </p>
                </div>
              )}

              {localLoginEnabled !== false && (
                <>
                  <div>
                    <Label htmlFor="email" className="text-sm text-foreground">
                      Email address
                    </Label>
                    <div className="mt-2">
                      <Input
                        id="email"
                        name="email"
                        type="email"
                        autoComplete="email"
                        required
                        onChange={(e) => setEmail(e.target.value)}
                        className="bg-background/60"
                        onKeyDown={(event) => {
                          if (event.key === "Enter") {
                            postData();
                          }
                        }}
                      />
                    </div>
                  </div>

                  <div>
                    <Label htmlFor="password" className="text-sm text-foreground">
                      Password
                    </Label>
                    <div className="mt-2">
                      <Input
                        id="password"
                        name="password"
                        type="password"
                        autoComplete="password"
                        required
                        onChange={(e) => setPassword(e.target.value)}
                        className="bg-background/60"
                        onKeyDown={(event) => {
                          if (event.key === "Enter") {
                            postData();
                          }
                        }}
                      />
                    </div>
                  </div>

                  <div className="flex items-center justify-between">
                    <div className="text-sm">
                      <Link
                        href="/auth/forgot-password"
                        className="font-medium text-primary hover:text-primary/80"
                      >
                        Forgot your password?
                      </Link>
                    </div>
                  </div>
                </>
              )}

              <div className="flex flex-col space-y-4">
                {localLoginEnabled !== false && (
                  <Button
                    type="submit"
                    onClick={postData}
                    className="w-full"
                  >
                    Sign In
                  </Button>
                )}

                {iap?.enabled && (
                  <Button
                    type="button"
                    variant={localLoginEnabled === false ? "default" : "outline"}
                    className="w-full"
                    onClick={() => {
                      window.location.href = iap.loginUrl;
                    }}
                  >
                    Sign in with Barefoot Coders SSO
                  </Button>
                )}

                {url && (
                  <Button
                    type="button"
                    variant="outline"
                    className="w-full"
                    onClick={() => { window.location.href = url; }}
                  >
                    {oidcLabel}
                  </Button>
                )}
              </div>
            </CardContent>
          </Card>
        )}

        <div className="mt-8 text-center flex flex-col space-y-2">
          <span className="font-bold text-foreground">
            Built with 💚 by Pepperminto Labs
          </span>
          
          <a  href={process.env.KNOWLEDGE_BASE_URL ?? process.env.BASE_URL ?? "https://pepperminto.dev"}
            target="_blank"
            className="text-foreground"
          >
            Help Center
          </a>
        </div>
      </div>
    </div>
  );
}
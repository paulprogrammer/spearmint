import React, { createContext, useContext, useEffect, useState } from "react";

export interface ResolvedBrandInfo {
  siteName: string;
  title: string;
  subtitle: string;
  logoUrl?: string | null;
  faviconUrl?: string | null;
  primaryColor: string;
  accentColor: string;
  footerText?: string | null;
  supportEmail?: string | null;
  customCss?: string | null;
}

export interface ResolvedAuthInfo {
  localLoginEnabled: boolean;
  iapEnabled: boolean;
  iapLoginUrl: string;
  oidc?: {
    enabled?: boolean;
    issuer?: string;
    clientId?: string;
    authorizationUrl?: string;
    buttonLabel?: string;
  };
}

export interface ResolvedTenantContext {
  hostname: string;
  matchedDomain: boolean;
  clientId: string | null;
  defaultBusinessUnitId: string | null;
  surface: "kb" | "portal" | "both";
  brand: ResolvedBrandInfo;
  auth: ResolvedAuthInfo;
  telemetry?: {
    enabled?: boolean;
    endpoint?: string;
    serviceName?: string;
    sampleRate?: number;
  };
}

const DEFAULT_BRAND: ResolvedTenantContext = {
  hostname: "",
  matchedDomain: false,
  clientId: null,
  defaultBusinessUnitId: null,
  surface: "both",
  brand: {
    siteName: "Spearmint",
    title: "Support Center",
    subtitle: "Search help articles and browse public support updates.",
    logoUrl: null,
    faviconUrl: null,
    primaryColor: "#0f766e",
    accentColor: "#14b8a6",
    footerText: null,
    supportEmail: null,
    customCss: null,
  },
  auth: {
    localLoginEnabled: false,
    iapEnabled: false,
    iapLoginUrl: "/api/v2/identity/auth/iap/login",
    oidc: {
      enabled: true,
      buttonLabel: "Sign in with SSO",
    },
  },
};

interface BrandContextValue {
  resolved: ResolvedTenantContext;
  loading: boolean;
  error: string | null;
  refresh: () => Promise<void>;
}

const BrandContext = createContext<BrandContextValue>({
  resolved: DEFAULT_BRAND,
  loading: true,
  error: null,
  refresh: async () => {},
});

export function BrandProvider({ children }: { children: React.ReactNode }) {
  const [resolved, setResolved] = useState<ResolvedTenantContext>(DEFAULT_BRAND);
  const [loading, setLoading] = useState(true);
  const [error, setError] = useState<string | null>(null);

  const load = async () => {
    try {
      setLoading(true);
      const res = await fetch("/api/v2/tenancy/resolve", {
        credentials: "include",
      });
      if (!res.ok) {
        throw new Error(`Brand resolution failed (${res.status})`);
      }
      const data = (await res.json()) as ResolvedTenantContext;
      setResolved({
        ...DEFAULT_BRAND,
        ...data,
        brand: { ...DEFAULT_BRAND.brand, ...(data.brand || {}) },
        auth: { ...DEFAULT_BRAND.auth, ...(data.auth || {}) },
      });
      setError(null);
    } catch (err: any) {
      setError(err?.message || "Failed to resolve tenant branding");
    } finally {
      setLoading(false);
    }
  };

  useEffect(() => {
    load();
  }, []);

  useEffect(() => {
    const b = resolved.brand;
    if (b.siteName) {
      document.title = b.siteName;
    }
    if (b.primaryColor) {
      document.documentElement.style.setProperty("--spearmint-primary", b.primaryColor);
    }
    if (b.accentColor) {
      document.documentElement.style.setProperty("--spearmint-accent", b.accentColor);
    }
    if (b.faviconUrl) {
      let link = document.querySelector<HTMLLinkElement>("link[rel='icon']");
      if (!link) {
        link = document.createElement("link");
        link.rel = "icon";
        document.head.appendChild(link);
      }
      link.href = b.faviconUrl;
    }
  }, [resolved]);

  return (
    <BrandContext.Provider value={{ resolved, loading, error, refresh: load }}>
      {children}
    </BrandContext.Provider>
  );
}

export function useBrand() {
  return useContext(BrandContext);
}

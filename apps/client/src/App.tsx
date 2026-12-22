//@ts-nocheck
import "../styles/globals.css";

import React, { Suspense, lazy } from "react";
import { Navigate, Route, Routes, useLocation } from "react-router-dom";
import { QueryClient, QueryClientProvider } from "@tanstack/react-query";
import { ThemeProvider } from "next-themes";

import { BrandProvider } from "../store/brand";
import { FeatureFlagsProvider } from "../store/flags";
import { SessionProvider, useUser } from "../store/session";
import { Toaster } from "@/shadcn/ui/toaster";

const PortalLayout = lazy(() => import("../layouts/portalLayout"));
const Settings = lazy(() => import("../layouts/settings"));
const ShadLayout = lazy(() => import("../layouts/shad"));

const queryClient = new QueryClient();

// Auth & Public White-Label pages (CNAME-scoped KB & public ticket browsing)
const LoginPage = lazy(() => import("../pages/auth/login"));
const OidcPage = lazy(() => import("../pages/auth/oidc"));
const PublicKnowledgeBasePage = lazy(() => import("../pages/kb/index"));
const PublicKnowledgeBaseArticlePage = lazy(() => import("../pages/kb/[slug]"));
const PublicTicketsPage = lazy(() => import("../pages/public-tickets/index"));
const PublicTicketDetailPage = lazy(() => import("../pages/public-tickets/[id]"));
const NotFoundPage = lazy(() => import("../pages/404"));

// Staff Dashboard & Core pages
const HomePage = lazy(() => import("../pages/index"));
const NewIssuePage = lazy(() => import("../pages/new"));
const IssuesIndexPage = lazy(() => import("../pages/issues/index"));
const IssuesOpenPage = lazy(() => import("../pages/issues/open"));
const IssuesClosedPage = lazy(() => import("../pages/issues/closed"));
const IssueDetailPage = lazy(() => import("../pages/issue/[id]"));
const NotificationsPage = lazy(() => import("../pages/notifications"));
const ProfilePage = lazy(() => import("../pages/profile"));
const DocumentsIndexPage = lazy(() => import("../pages/documents/index"));
const DocumentDetailPage = lazy(() => import("../pages/documents/[id]"));
const KnowledgeBaseIndexPage = lazy(() => import("../pages/knowledge-base/index"));
const KnowledgeBaseDetailPage = lazy(() => import("../pages/knowledge-base/[id]"));

// Staff Settings pages
const SettingsIndexPage = lazy(() => import("../pages/settings/index"));
const SettingsFlagsPage = lazy(() => import("../pages/settings/flags"));

// Admin pages (Provider Console)
const AdminIndexPage = lazy(() => import("../pages/admin/index"));
const AdminPlatformPage = lazy(() => import("../pages/admin/platform"));
const AdminClientsIndexPage = lazy(() => import("../pages/admin/clients/index"));
const AdminClientsNewPage = lazy(() => import("../pages/admin/clients/new"));
const AdminClientDetailPage = lazy(() => import("../pages/admin/clients/[id]"));
const AdminKnowledgeBasePage = lazy(() => import("../pages/admin/knowledge-base"));
const AdminRolesIndexPage = lazy(() => import("../pages/admin/roles/index"));
const AdminRolesNewPage = lazy(() => import("../pages/admin/roles/new"));
const AdminRoleDetailPage = lazy(() => import("../pages/admin/roles/[id]"));
const AdminTicketsPage = lazy(() => import("../pages/admin/tickets"));
const AdminUsersInternalIndexPage = lazy(() => import("../pages/admin/users/internal/index"));
const AdminWebhooksPage = lazy(() => import("../pages/admin/webhooks"));

// Portal pages
const PortalIndexPage = lazy(() => import("../pages/portal/index"));
const PortalNewPage = lazy(() => import("../pages/portal/new"));
const PortalIssuesIndexPage = lazy(() => import("../pages/portal/issues/index"));
const PortalIssuesOpenPage = lazy(() => import("../pages/portal/issues/open"));
const PortalIssuesClosedPage = lazy(() => import("../pages/portal/issues/closed"));
const PortalIssueDetailPage = lazy(() => import("../pages/portal/issue/[id]"));
const PortalNotificationsPage = lazy(() => import("../pages/portal/notifications"));
const PortalProfilePage = lazy(() => import("../pages/portal/profile"));
const PortalSettingsFlagsPage = lazy(() => import("../pages/portal/settings/flags"));

function PageFallback() {
  return (
    <div className="flex h-screen justify-center items-center text-muted-foreground" />
  );
}

function Auth({ children }: { children: React.ReactNode }) {
  const { loading, user } = useUser();

  React.useEffect(() => {
    if (loading) return;
  }, [user, loading]);

  if (user) {
    return <>{children}</>;
  }

  return (
    <div className="flex h-screen justify-center items-center text-green-600" />
  );
}

function AppRoutes() {
  return (
    <Suspense fallback={<PageFallback />}>
      <Routes>
        {/* Auth & Public White-Label Surface */}
        <Route path="/auth/login" element={<LoginPage />} />
        <Route path="/auth/oidc" element={<OidcPage />} />
        <Route path="/kb" element={<PublicKnowledgeBasePage />} />
        <Route path="/kb/:slug" element={<PublicKnowledgeBaseArticlePage />} />
        <Route path="/public-tickets" element={<PublicTicketsPage />} />
        <Route path="/public-tickets/:id" element={<PublicTicketDetailPage />} />
        <Route path="/submit" element={<Navigate to="/auth/login" replace />} />

        {/* Staff Core */}
        <Route path="/" element={<HomePage />} />
        <Route path="/en" element={<Navigate to="/" replace />} />
        <Route path="/en/*" element={<Navigate to="/" replace />} />
        <Route path="/new" element={<NewIssuePage />} />
        <Route path="/issues" element={<IssuesIndexPage />} />
        <Route path="/issues/open" element={<IssuesOpenPage />} />
        <Route path="/issues/closed" element={<IssuesClosedPage />} />
        <Route path="/issue/:id" element={<IssueDetailPage />} />
        <Route path="/notifications" element={<NotificationsPage />} />
        <Route path="/profile" element={<ProfilePage />} />
        <Route path="/documents" element={<DocumentsIndexPage />} />
        <Route path="/documents/:id" element={<DocumentDetailPage />} />
        <Route path="/knowledge-base" element={<KnowledgeBaseIndexPage />} />
        <Route path="/knowledge-base/:id" element={<KnowledgeBaseDetailPage />} />

        {/* Staff Settings */}
        <Route path="/settings" element={<SettingsIndexPage />} />
        <Route path="/settings/flags" element={<SettingsFlagsPage />} />

        {/* Admin (Provider Control Plane) */}
        <Route path="/admin" element={<AdminIndexPage />} />
        <Route path="/admin/platform" element={<AdminPlatformPage />} />
        <Route path="/admin/clients" element={<AdminClientsIndexPage />} />
        <Route path="/admin/clients/new" element={<AdminClientsNewPage />} />
        <Route path="/admin/clients/:id" element={<AdminClientDetailPage />} />
        <Route path="/admin/knowledge-base" element={<AdminKnowledgeBasePage />} />
        <Route path="/admin/roles" element={<AdminRolesIndexPage />} />
        <Route path="/admin/roles/new" element={<AdminRolesNewPage />} />
        <Route path="/admin/roles/:id" element={<AdminRoleDetailPage />} />
        <Route path="/admin/tickets" element={<AdminTicketsPage />} />
        <Route path="/admin/users/internal" element={<AdminUsersInternalIndexPage />} />
        <Route path="/admin/webhooks" element={<AdminWebhooksPage />} />

        {/* External Portal */}
        <Route path="/portal" element={<PortalIndexPage />} />
        <Route path="/portal/new" element={<PortalNewPage />} />
        <Route path="/portal/issues" element={<PortalIssuesIndexPage />} />
        <Route path="/portal/issues/open" element={<PortalIssuesOpenPage />} />
        <Route path="/portal/issues/closed" element={<PortalIssuesClosedPage />} />
        <Route path="/portal/issue/:id" element={<PortalIssueDetailPage />} />
        <Route path="/portal/notifications" element={<PortalNotificationsPage />} />
        <Route path="/portal/profile" element={<PortalProfilePage />} />
        <Route path="/portal/settings/flags" element={<PortalSettingsFlagsPage />} />

        {/* Fallback */}
        <Route path="*" element={<NotFoundPage />} />
      </Routes>
    </Suspense>
  );
}

export default function App() {
  const location = useLocation();
  const pathname = location.pathname;

  const isPublicSurface =
    pathname.startsWith("/auth") ||
    pathname === "/submit" ||
    pathname === "/kb" ||
    pathname.startsWith("/kb/") ||
    pathname === "/public-tickets" ||
    pathname.startsWith("/public-tickets/");

  if (isPublicSurface) {
    return (
      <ThemeProvider attribute="class" defaultTheme="dark" enableSystem>
        <QueryClientProvider client={queryClient}>
          <FeatureFlagsProvider>
<BrandProvider>
            <AppRoutes />
            <Toaster />
          </BrandProvider>
</FeatureFlagsProvider>
        </QueryClientProvider>
      </ThemeProvider>
    );
  }

  if (pathname.includes("/portal")) {
    return (
      <ThemeProvider attribute="class" defaultTheme="dark" enableSystem>
        <QueryClientProvider client={queryClient}>
          <FeatureFlagsProvider>
            <BrandProvider>
              <SessionProvider>
                <Auth>
                  <Suspense fallback={null}>
                    <PortalLayout>
                      <AppRoutes />
                      <Toaster />
                    </PortalLayout>
                  </Suspense>
                </Auth>
              </SessionProvider>
            </BrandProvider>
          </FeatureFlagsProvider>
        </QueryClientProvider>
      </ThemeProvider>
    );
  }

  if (pathname.includes("/settings")) {
    return (
      <ThemeProvider attribute="class" defaultTheme="dark" enableSystem>
        <QueryClientProvider client={queryClient}>
          <FeatureFlagsProvider>
            <BrandProvider>
              <SessionProvider>
                <Auth>
                  <Suspense fallback={null}>
                    <ShadLayout>
                      <Settings>
                        <AppRoutes />
                        <Toaster />
                      </Settings>
                    </ShadLayout>
                  </Suspense>
                </Auth>
              </SessionProvider>
            </BrandProvider>
          </FeatureFlagsProvider>
        </QueryClientProvider>
      </ThemeProvider>
    );
  }

  return (
    <ThemeProvider attribute="class" defaultTheme="dark" enableSystem>
      <QueryClientProvider client={queryClient}>
        <FeatureFlagsProvider>
          <BrandProvider>
            <SessionProvider>
              <Auth>
                <Suspense fallback={null}>
                  <ShadLayout>
                    <AppRoutes />
                    <Toaster />
                  </ShadLayout>
                </Suspense>
              </Auth>
            </SessionProvider>
          </BrandProvider>
        </FeatureFlagsProvider>
      </QueryClientProvider>
    </ThemeProvider>
  );
}

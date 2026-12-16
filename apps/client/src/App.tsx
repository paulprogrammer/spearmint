//@ts-nocheck
import "@radix-ui/themes/styles.css";
import "../styles/globals.css";

import React, { Suspense, lazy } from "react";
import { Route, Routes, useLocation } from "react-router-dom";
import { Theme } from "@radix-ui/themes";
import { QueryClient, QueryClientProvider } from "@tanstack/react-query";
import { ThemeProvider } from "next-themes";

import { SessionProvider, useUser } from "../store/session";
import PortalLayout from "../layouts/portalLayout";
import Settings from "../layouts/settings";
import ShadLayout from "../layouts/shad";
import { Toaster } from "@/shadcn/ui/toaster";

const queryClient = new QueryClient();

// Auth & Public pages
const LoginPage = lazy(() => import("../pages/auth/login"));
const OidcPage = lazy(() => import("../pages/auth/oidc"));
const OauthPage = lazy(() => import("../pages/auth/oauth"));
const RegisterPage = lazy(() => import("../pages/auth/register"));
const ForgotPasswordPage = lazy(() => import("../pages/auth/forgot-password"));
const ResetPasswordPage = lazy(() => import("../pages/auth/reset-password"));
const SubmitPage = lazy(() => import("../pages/submit"));
const OnboardingPage = lazy(() => import("../pages/onboarding"));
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
const QueueDetailPage = lazy(() => import("../pages/queue/[id]"));

// Staff Settings pages
const SettingsIndexPage = lazy(() => import("../pages/settings/index"));
const SettingsFlagsPage = lazy(() => import("../pages/settings/flags"));
const SettingsNotificationsPage = lazy(() => import("../pages/settings/notifications"));
const SettingsPasswordPage = lazy(() => import("../pages/settings/password"));
const SettingsSessionsPage = lazy(() => import("../pages/settings/sessions"));

// Admin pages
const AdminIndexPage = lazy(() => import("../pages/admin/index"));
const AdminAuthenticationPage = lazy(() => import("../pages/admin/authentication"));
const AdminClientsIndexPage = lazy(() => import("../pages/admin/clients/index"));
const AdminClientsNewPage = lazy(() => import("../pages/admin/clients/new"));
const AdminClientDetailPage = lazy(() => import("../pages/admin/clients/[id]"));
const AdminEmailQueuesIndexPage = lazy(() => import("../pages/admin/email-queues/index"));
const AdminEmailQueuesNewPage = lazy(() => import("../pages/admin/email-queues/new"));
const AdminEmailQueuesOauthPage = lazy(() => import("../pages/admin/email-queues/oauth"));
const AdminKnowledgeBasePage = lazy(() => import("../pages/admin/knowledge-base"));
const AdminKnowledgeBaseBrandingPage = lazy(() => import("../pages/admin/knowledge-base-branding"));
const AdminLogsPage = lazy(() => import("../pages/admin/logs"));
const AdminRolesIndexPage = lazy(() => import("../pages/admin/roles/index"));
const AdminRolesNewPage = lazy(() => import("../pages/admin/roles/new"));
const AdminRoleDetailPage = lazy(() => import("../pages/admin/roles/[id]"));
const AdminSmtpIndexPage = lazy(() => import("../pages/admin/smtp/index"));
const AdminSmtpOauthPage = lazy(() => import("../pages/admin/smtp/oauth"));
const AdminSmtpTemplateDetailPage = lazy(() => import("../pages/admin/smtp/templates/[id]"));
const AdminTicketsPage = lazy(() => import("../pages/admin/tickets"));
const AdminUsersInternalIndexPage = lazy(() => import("../pages/admin/users/internal/index"));
const AdminUsersInternalNewPage = lazy(() => import("../pages/admin/users/internal/new"));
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
const PortalSettingsNotificationsPage = lazy(() => import("../pages/portal/settings/notifications"));
const PortalSettingsPasswordPage = lazy(() => import("../pages/portal/settings/password"));
const PortalSettingsSessionsPage = lazy(() => import("../pages/portal/settings/sessions"));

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
        {/* Auth & Public */}
        <Route path="/auth/login" element={<LoginPage />} />
        <Route path="/auth/oidc" element={<OidcPage />} />
        <Route path="/auth/oauth" element={<OauthPage />} />
        <Route path="/auth/register" element={<RegisterPage />} />
        <Route path="/auth/forgot-password" element={<ForgotPasswordPage />} />
        <Route path="/auth/reset-password" element={<ResetPasswordPage />} />
        <Route path="/submit" element={<SubmitPage />} />
        <Route path="/onboarding" element={<OnboardingPage />} />

        {/* Staff Core */}
        <Route path="/" element={<HomePage />} />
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
        <Route path="/queue/:id" element={<QueueDetailPage />} />

        {/* Staff Settings */}
        <Route path="/settings" element={<SettingsIndexPage />} />
        <Route path="/settings/flags" element={<SettingsFlagsPage />} />
        <Route path="/settings/notifications" element={<SettingsNotificationsPage />} />
        <Route path="/settings/password" element={<SettingsPasswordPage />} />
        <Route path="/settings/sessions" element={<SettingsSessionsPage />} />

        {/* Admin */}
        <Route path="/admin" element={<AdminIndexPage />} />
        <Route path="/admin/authentication" element={<AdminAuthenticationPage />} />
        <Route path="/admin/clients" element={<AdminClientsIndexPage />} />
        <Route path="/admin/clients/new" element={<AdminClientsNewPage />} />
        <Route path="/admin/clients/:id" element={<AdminClientDetailPage />} />
        <Route path="/admin/email-queues" element={<AdminEmailQueuesIndexPage />} />
        <Route path="/admin/email-queues/new" element={<AdminEmailQueuesNewPage />} />
        <Route path="/admin/email-queues/oauth" element={<AdminEmailQueuesOauthPage />} />
        <Route path="/admin/knowledge-base" element={<AdminKnowledgeBasePage />} />
        <Route path="/admin/knowledge-base-branding" element={<AdminKnowledgeBaseBrandingPage />} />
        <Route path="/admin/logs" element={<AdminLogsPage />} />
        <Route path="/admin/roles" element={<AdminRolesIndexPage />} />
        <Route path="/admin/roles/new" element={<AdminRolesNewPage />} />
        <Route path="/admin/roles/:id" element={<AdminRoleDetailPage />} />
        <Route path="/admin/smtp" element={<AdminSmtpIndexPage />} />
        <Route path="/admin/smtp/oauth" element={<AdminSmtpOauthPage />} />
        <Route path="/admin/smtp/templates/:id" element={<AdminSmtpTemplateDetailPage />} />
        <Route path="/admin/tickets" element={<AdminTicketsPage />} />
        <Route path="/admin/users/internal" element={<AdminUsersInternalIndexPage />} />
        <Route path="/admin/users/internal/new" element={<AdminUsersInternalNewPage />} />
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
        <Route path="/portal/settings/notifications" element={<PortalSettingsNotificationsPage />} />
        <Route path="/portal/settings/password" element={<PortalSettingsPasswordPage />} />
        <Route path="/portal/settings/sessions" element={<PortalSettingsSessionsPage />} />

        {/* Fallback */}
        <Route path="*" element={<NotFoundPage />} />
      </Routes>
    </Suspense>
  );
}

export default function App() {
  const location = useLocation();
  const pathname = location.pathname;

  if (pathname.startsWith("/auth") || pathname === "/submit") {
    return (
      <ThemeProvider attribute="class" defaultTheme="dark" enableSystem>
        <AppRoutes />
        <Toaster />
      </ThemeProvider>
    );
  }

  if (pathname === "/onboarding") {
    return (
      <ThemeProvider attribute="class" defaultTheme="dark" enableSystem>
        <SessionProvider>
          <AppRoutes />
          <Toaster />
        </SessionProvider>
      </ThemeProvider>
    );
  }

  if (pathname.includes("/portal")) {
    return (
      <ThemeProvider attribute="class" defaultTheme="dark" enableSystem>
        <SessionProvider>
          <Theme appearance="inherit">
            <QueryClientProvider client={queryClient}>
              <Auth>
                <PortalLayout>
                  <AppRoutes />
                  <Toaster />
                </PortalLayout>
              </Auth>
            </QueryClientProvider>
          </Theme>
        </SessionProvider>
      </ThemeProvider>
    );
  }

  if (pathname.includes("/settings")) {
    return (
      <ThemeProvider attribute="class" defaultTheme="dark" enableSystem>
        <SessionProvider>
          <Theme appearance="inherit">
            <QueryClientProvider client={queryClient}>
              <Auth>
                <ShadLayout>
                  <Settings>
                    <AppRoutes />
                    <Toaster />
                  </Settings>
                </ShadLayout>
              </Auth>
            </QueryClientProvider>
          </Theme>
        </SessionProvider>
      </ThemeProvider>
    );
  }

  return (
    <ThemeProvider attribute="class" defaultTheme="dark" enableSystem>
      <SessionProvider>
        <Theme appearance="inherit">
          <QueryClientProvider client={queryClient}>
            <Auth>
              <ShadLayout>
                <AppRoutes />
                <Toaster />
              </ShadLayout>
            </Auth>
          </QueryClientProvider>
        </Theme>
      </SessionProvider>
    </ThemeProvider>
  );
}

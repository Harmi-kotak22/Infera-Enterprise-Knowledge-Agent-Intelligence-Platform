import { lazy, Suspense } from 'react'
import { Navigate, Outlet, Route, Routes, useLocation } from 'react-router-dom'
import { useAuth } from './auth/AuthContext'
import AuthPage from './auth/AuthPage'
import { ErrorState, Spinner } from './components/ui'
import AppLayout from './layouts/AppLayout'
import AuthLandingPage from './pages/AuthLandingPage'
import DashboardPage from './pages/DashboardPage'
import DocumentDetailsPage from './pages/DocumentDetailsPage'
import DocumentLibraryPage from './pages/DocumentLibraryPage'
import InvitationPage from './pages/InvitationPage'
import IndexingConfigurationsPage from './pages/IndexingConfigurationsPage'
import IndexingOverviewPage from './pages/IndexingOverviewPage'
import IndexingRunDetailsPage from './pages/IndexingRunDetailsPage'
import IndexingRunsPage from './pages/IndexingRunsPage'
import EmailVerificationPage from './pages/EmailVerificationPage'
import NoWorkspacePage from './pages/NoWorkspacePage'
import OrganizationRegistrationPage from './pages/OrganizationRegistrationPage'
import OrganizationSettingsPage from './pages/OrganizationSettingsPage'
import PlatformAdminPage from './pages/PlatformAdminPage'
import ProfilePage from './pages/ProfilePage'
import TeamPage from './pages/TeamPage'
import { WorkspaceProvider } from './workspace/WorkspaceProvider'
import { useWorkspace } from './workspace/useWorkspace'

const AssistantPage = lazy(() => import('./pages/AssistantPage'))
const RetrievalLabPage = lazy(() => import('./pages/RetrievalLabPage'))

function PublicOnlyRoute() {
  const { session, loading } = useAuth()

  if (loading) {
    return <FullScreenLoading label="Checking your session…" />
  }
  if (session) {
    return <Navigate to="/workspace" replace />
  }
  return <Outlet />
}

function PlatformLoginRoute() {
  const { session, loading } = useAuth()

  if (loading) {
    return <FullScreenLoading label="Checking your session…" />
  }
  if (session) {
    return <Navigate to="/workspace" replace />
  }
  return <AuthPage mode="platform-login" redirectTo="/platform" />
}

function RequireAuthentication() {
  const { session, loading } = useAuth()
  const location = useLocation()

  if (loading) {
    return <FullScreenLoading label="Restoring your session…" />
  }
  if (!session) {
    return <Navigate to="/login" replace state={{ from: location }} />
  }
  return <Outlet />
}

function RequireVerifiedEmail() {
  const { loading, error, verificationRequired, refreshWorkspace } =
    useWorkspace()

  if (loading) {
    return <FullScreenLoading label="Verifying your account…" />
  }
  if (error) {
    return <FullScreenError error={error} onRetry={refreshWorkspace} />
  }
  if (verificationRequired) {
    return <Navigate to="/verify-email" replace />
  }
  return <Outlet />
}

function RequireNoWorkspaceAccess() {
  const {
    loading,
    error,
    capabilities,
    organizations,
    registrationRequests,
    refreshWorkspace,
  } = useWorkspace()

  if (loading) {
    return <FullScreenLoading label="Checking your workspace access…" />
  }
  if (error) {
    return <FullScreenError error={error} onRetry={refreshWorkspace} />
  }
  if (window.sessionStorage.getItem('infera.invitation.token')) {
    return <Navigate to="/accept-invitation" replace />
  }
  if (capabilities.is_platform_admin) {
    return <Navigate to="/platform" replace />
  }
  if (organizations.length > 0) {
    return <Navigate to="/overview" replace />
  }
  if (registrationRequests.length > 0) {
    return <Navigate to="/registration-status" replace />
  }
  return <Outlet />
}

function RequireOrganization() {
  const { loading, error, organizations, activeOrganization, refreshWorkspace } =
    useWorkspace()

  if (loading) {
    return <FullScreenLoading label="Loading your workspace…" />
  }
  if (error) {
    return <FullScreenError error={error} onRetry={refreshWorkspace} />
  }
  if (organizations.length === 0) {
    return <Navigate to="/no-access" replace />
  }
  if (!activeOrganization) {
    return <FullScreenLoading label="Selecting your workspace…" />
  }
  return <Outlet />
}

function RequirePlatformAdministrator() {
  const { loading, error, capabilities, refreshWorkspace } = useWorkspace()

  if (loading) {
    return <FullScreenLoading label="Checking platform access…" />
  }
  if (error) {
    return <FullScreenError error={error} onRetry={refreshWorkspace} />
  }
  if (!capabilities.is_platform_admin) {
    return <Navigate to="/no-access" replace />
  }
  return <Outlet />
}

function RequireIndexingAdministrator() {
  const { loading, error, role, refreshWorkspace } = useWorkspace()

  if (loading) {
    return <FullScreenLoading label="Checking organization permissions…" />
  }
  if (error) {
    return <FullScreenError error={error} onRetry={refreshWorkspace} />
  }
  if (role !== 'ADMIN') {
    return <Navigate to="/documents" replace />
  }
  return <Outlet />
}

function WorkspaceRedirect() {
  const {
    loading,
    error,
    verificationRequired,
    capabilities,
    organizations,
    registrationRequests,
    refreshWorkspace,
  } = useWorkspace()

  if (loading) {
    return <FullScreenLoading label="Loading your account…" />
  }
  if (error) {
    return <FullScreenError error={error} onRetry={refreshWorkspace} />
  }
  if (verificationRequired) {
    return <Navigate to="/verify-email" replace />
  }
  if (window.sessionStorage.getItem('infera.invitation.token')) {
    return <Navigate to="/accept-invitation" replace />
  }
  if (capabilities.is_platform_admin) {
    return <Navigate to="/platform" replace />
  }
  if (organizations.length > 0) {
    return <Navigate to="/overview" replace />
  }
  if (registrationRequests.length > 0) {
    return <Navigate to="/registration-status" replace />
  }
  return <Navigate to="/no-access" replace />
}

function FullScreenLoading({ label }) {
  return (
    <main className="full-screen-state">
      <Spinner label={label} />
    </main>
  )
}

function FullScreenError({ error, onRetry }) {
  return (
    <main className="full-screen-state">
      <ErrorState
        title="We couldn’t load your account"
        message={error.message}
        onRetry={onRetry}
      />
    </main>
  )
}

function AppRoutes() {
  const { loading } = useAuth()

  return (
    <Routes>
      <Route element={<PublicOnlyRoute />}>
        <Route path="/" element={<AuthLandingPage />} />
        <Route path="/login" element={<AuthPage mode="login" />} />
      </Route>
      <Route path="/platform/login" element={<PlatformLoginRoute />} />

      <Route path="/register" element={<Navigate to="/register-organization" replace />} />
      <Route path="/verify-email" element={<EmailVerificationPage />} />
      <Route
        path="/register-organization"
        element={<OrganizationRegistrationPage />}
      />
      <Route path="/join" element={<InvitationPage />} />
      <Route path="/accept-invitation" element={<InvitationPage />} />

      <Route element={<RequireAuthentication />}>
        <Route element={<RequireVerifiedEmail />}>
          <Route path="/onboarding" element={<Navigate to="/workspace" replace />} />
          <Route path="/registration-status" element={<OrganizationRegistrationPage />} />
          <Route element={<RequireNoWorkspaceAccess />}>
            <Route path="/no-access" element={<NoWorkspacePage />} />
          </Route>
          <Route path="/workspace" element={<WorkspaceRedirect />} />
          <Route element={<RequirePlatformAdministrator />}>
            <Route element={<AppLayout />}>
              <Route path="/platform" element={<PlatformAdminPage />} />
            </Route>
          </Route>
          <Route element={<RequireOrganization />}>
            <Route element={<AppLayout />}>
              <Route path="/overview" element={<DashboardPage />} />
              <Route
                path="/assistant"
                element={
                  <Suspense fallback={<FullScreenLoading label="Loading assistant…" />}>
                    <AssistantPage />
                  </Suspense>
                }
              />
              <Route
                path="/assistant/:conversationId"
                element={
                  <Suspense fallback={<FullScreenLoading label="Loading assistant…" />}>
                    <AssistantPage />
                  </Suspense>
                }
              />
              <Route path="/documents" element={<DocumentLibraryPage />} />
              <Route path="/documents/:documentId" element={<DocumentDetailsPage />} />
              <Route element={<RequireIndexingAdministrator />}>
                <Route path="/indexing" element={<IndexingOverviewPage />} />
                <Route path="/indexing/configurations" element={<IndexingConfigurationsPage />} />
                <Route path="/indexing/runs" element={<IndexingRunsPage />} />
                <Route path="/indexing/runs/:runId" element={<IndexingRunDetailsPage />} />
                <Route
                  path="/retrieval-lab"
                  element={
                    <Suspense fallback={<FullScreenLoading label="Loading Retrieval Lab…" />}>
                      <RetrievalLabPage />
                    </Suspense>
                  }
                />
              </Route>
              <Route path="/team" element={<TeamPage />} />
              <Route path="/organization" element={<OrganizationSettingsPage />} />
              <Route path="/profile" element={<ProfilePage />} />
              <Route path="*" element={<Navigate to="/workspace" replace />} />
            </Route>
          </Route>
        </Route>
      </Route>

      <Route
        path="*"
        element={
          loading ? <FullScreenLoading label="Loading Infera…" /> : <Navigate to="/" replace />
        }
      />
    </Routes>
  )
}

export default function App() {
  return (
    <WorkspaceProvider>
      <AppRoutes />
    </WorkspaceProvider>
  )
}

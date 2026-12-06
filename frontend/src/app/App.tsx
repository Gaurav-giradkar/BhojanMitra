import { BrowserRouter, Navigate, Route, Routes } from 'react-router-dom';
import { AdminOrgDetailPage } from '../features/admin/AdminOrgDetailPage';
import { AdminQueuePage } from '../features/admin/AdminQueuePage';
import { AdminEligibilityPage } from '../features/allocations/AdminEligibilityPage';
import { AdminMatchingPage } from '../features/allocations/AdminMatchingPage';
import { AdminOperationsPage } from '../features/allocations/AdminOperationsPage';
import { ConnectionPage } from '../features/allocations/ConnectionPage';
import { NgoWorkspacePage } from '../features/allocations/NgoWorkspacePage';
import { AccountPage } from '../features/auth/AccountPage';
import { LandingPage } from '../features/landing/LandingPage';
import { VolunteerPage } from '../features/logistics/VolunteerPage';
import { DonationDetailPage } from '../features/donations/DonationDetailPage';
import { DonationFormPage } from '../features/donations/DonationFormPage';
import { DonationListPage } from '../features/donations/DonationListPage';
import { DonorDashboardPage } from '../features/donations/DonorDashboardPage';
import { AuthProvider } from '../features/auth/AuthProvider';
import { useAuth } from '../features/auth/authContext';
import { RequireAuth } from '../features/auth/RequireAuth';
import { SignInPage } from '../features/auth/SignInPage';
import { ActiveOrgProvider } from '../features/organizations/ActiveOrgContext';
import { EditOrganizationPage } from '../features/organizations/EditOrganizationPage';
import { HomePage } from '../features/organizations/HomePage';
import { OnboardingPage } from '../features/organizations/OnboardingPage';
import { OrganizationDetailPage } from '../features/organizations/OrganizationDetailPage';
import { SystemStatusPage } from '../features/system/SystemStatusPage';
import { WorkspacePendingPage } from '../features/system/WorkspacePendingPage';
import { AppShell } from './AppShell';
import { WORKSPACES } from './navigation';

function Landing() {
  const { status } = useAuth();
  if (status === 'signed_in') return <Navigate to="/home" replace />;
  return status === 'loading' ? null : <LandingPage />;
}

const guard = (el: React.ReactNode, capability?: 'donor' | 'ngo' | 'volunteer' | 'admin') => (
  <RequireAuth capability={capability}>{el}</RequireAuth>
);

export function App() {
  return (
    <AuthProvider>
      <ActiveOrgProvider>
        <BrowserRouter>
          <Routes>
            <Route element={<AppShell />}>
              <Route index element={<Landing />} />
              <Route path="/system" element={<SystemStatusPage />} />
              <Route path="/sign-in" element={<SignInPage />} />
              <Route path="/home" element={guard(<HomePage />)} />
              <Route path="/account" element={guard(<AccountPage />)} />
              <Route path="/organizations/new" element={guard(<OnboardingPage />)} />
              <Route path="/organizations/:id" element={guard(<OrganizationDetailPage />)} />
              <Route path="/organizations/:id/edit" element={guard(<EditOrganizationPage />)} />
              <Route path="/admin/organizations" element={guard(<AdminQueuePage />, 'admin')} />
              <Route
                path="/admin/organizations/:id"
                element={guard(<AdminOrgDetailPage />, 'admin')}
              />
              <Route path="/donor" element={guard(<DonorDashboardPage />, 'donor')} />
              <Route path="/donor/donations" element={guard(<DonationListPage />, 'donor')} />
              <Route path="/donor/donations/new" element={guard(<DonationFormPage />, 'donor')} />
              <Route path="/donor/donations/:id" element={guard(<DonationDetailPage />, 'donor')} />
              <Route
                path="/donor/donations/:id/edit"
                element={guard(<DonationFormPage />, 'donor')}
              />
              {WORKSPACES.filter((w) => !['admin', 'donor', 'ngo', 'volunteer'].includes(w.id)).map(
                (w) => (
                  <Route
                    key={w.id}
                    path={w.path}
                    element={guard(<WorkspacePendingPage workspace={w} />, w.id)}
                  />
                ),
              )}
              <Route path="/admin" element={guard(<AdminOperationsPage />, 'admin')} />
              <Route path="/admin/eligibility" element={guard(<AdminEligibilityPage />, 'admin')} />
              <Route path="/admin/matching/:id" element={guard(<AdminMatchingPage />, 'admin')} />
              <Route path="/ngo" element={guard(<NgoWorkspacePage />, 'ngo')} />
              <Route path="/volunteer" element={guard(<VolunteerPage />)} />
              <Route path="/connections/:id" element={guard(<ConnectionPage />)} />
              <Route path="*" element={<Landing />} />
            </Route>
          </Routes>
        </BrowserRouter>
      </ActiveOrgProvider>
    </AuthProvider>
  );
}

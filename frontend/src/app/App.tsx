import { BrowserRouter, Navigate, Route, Routes } from 'react-router-dom';
import { AdminOrgDetailPage } from '../features/admin/AdminOrgDetailPage';
import { AdminQueuePage } from '../features/admin/AdminQueuePage';
import { AccountPage } from '../features/auth/AccountPage';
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
  return <Navigate to={status === 'signed_in' ? '/home' : '/sign-in'} replace />;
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
              {WORKSPACES.filter((w) => w.id !== 'admin').map((w) => (
                <Route
                  key={w.id}
                  path={w.path}
                  element={guard(<WorkspacePendingPage workspace={w} />, w.id)}
                />
              ))}
              <Route path="/admin" element={<Navigate to="/admin/organizations" replace />} />
              <Route path="*" element={<Landing />} />
            </Route>
          </Routes>
        </BrowserRouter>
      </ActiveOrgProvider>
    </AuthProvider>
  );
}

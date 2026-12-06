import { render, screen } from '@testing-library/react';
import { MemoryRouter, Route, Routes } from 'react-router-dom';
import { describe, expect, it } from 'vitest';
import type { MeData } from '../../types/api';
import { AuthContext, type AuthContextValue } from './authContext';
import { RequireAuth } from './RequireAuth';

const ME: MeData = {
  user: {
    id: 'u1',
    email: 'a@example.invalid',
    display_name: 'A',
    phone: null,
    status: 'ACTIVE',
    last_login_at: null,
    created_at: '2026-12-06T00:00:00Z',
  },
  memberships: [],
  volunteer_profile: null,
  is_platform_admin: false,
  capabilities: { donor: false, ngo: false, volunteer: false, admin: true },
};

function renderAt(value: Partial<AuthContextValue>, capability?: 'admin' | 'donor') {
  const ctx: AuthContextValue = {
    status: 'signed_out',
    firebaseUser: null,
    me: null,
    error: null,
    signOut: async () => undefined,
    reloadMe: async () => undefined,
    ...value,
  };
  return render(
    <AuthContext.Provider value={ctx}>
      <MemoryRouter initialEntries={['/protected']}>
        <Routes>
          <Route path="/sign-in" element={<p data-testid="sign-in-route">sign in</p>} />
          <Route
            path="/protected"
            element={
              <RequireAuth capability={capability}>
                <p data-testid="protected-content">secret</p>
              </RequireAuth>
            }
          />
        </Routes>
      </MemoryRouter>
    </AuthContext.Provider>,
  );
}

describe('RequireAuth', () => {
  it('redirects signed-out users to sign-in', () => {
    renderAt({ status: 'signed_out' });
    expect(screen.getByTestId('sign-in-route')).toBeInTheDocument();
  });

  it('renders content for a signed-in user', () => {
    renderAt({ status: 'signed_in', me: ME });
    expect(screen.getByTestId('protected-content')).toBeInTheDocument();
  });

  it('uses server capabilities for workspace access', () => {
    renderAt({ status: 'signed_in', me: ME }, 'donor');
    expect(screen.getByTestId('no-capability-donor')).toBeInTheDocument();
    expect(screen.queryByTestId('protected-content')).not.toBeInTheDocument();
  });

  it('shows the server error when /me is forbidden', async () => {
    const { ApiError } = await import('../../lib/apiClient');
    renderAt({
      status: 'error',
      error: new ApiError(403, 'FORBIDDEN', 'This account is suspended.'),
    });
    expect(screen.getByTestId('auth-error')).toHaveTextContent('Access blocked');
  });
});

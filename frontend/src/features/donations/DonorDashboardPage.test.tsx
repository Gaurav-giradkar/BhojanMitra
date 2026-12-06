import { render, screen } from '@testing-library/react';
import { MemoryRouter } from 'react-router-dom';
import { describe, expect, it, vi } from 'vitest';
import type { MeData } from '../../types/api';
import { AuthContext, type AuthContextValue } from '../auth/authContext';
import { ActiveOrgProvider } from '../organizations/ActiveOrgContext';
import { DonorDashboardPage } from './DonorDashboardPage';

const me = (verification: string): MeData => ({
  user: {
    id: 'u1',
    email: null,
    display_name: 'A',
    phone: null,
    status: 'ACTIVE',
    last_login_at: null,
    created_at: '',
  },
  memberships: [
    {
      id: 'm1',
      organization_id: 'org-1',
      organization_type: 'DONOR',
      organization_display_name: 'Annapurna',
      verification_status: verification,
      operational_status: 'ACTIVE',
      membership_role: 'OWNER',
      status: 'ACTIVE',
    },
  ],
  volunteer_profile: null,
  is_platform_admin: false,
  capabilities: { donor: true, ngo: false, volunteer: false, admin: false },
});

function renderWith(m: MeData) {
  const ctx = {
    status: 'signed_in',
    firebaseUser: null,
    me: m,
    error: null,
    signOut: async () => undefined,
    reloadMe: async () => undefined,
  } as AuthContextValue;
  render(
    <AuthContext.Provider value={ctx}>
      <ActiveOrgProvider>
        <MemoryRouter>
          <DonorDashboardPage />
        </MemoryRouter>
      </ActiveOrgProvider>
    </AuthContext.Provider>,
  );
}

const ok = (data: unknown) =>
  new Response(JSON.stringify({ data, meta: { request_id: 'r', total: 0 } }), { status: 200 });

describe('DonorDashboardPage', () => {
  it('shows server counts by status and an empty recent list', async () => {
    const fetchMock = vi.spyOn(globalThis, 'fetch').mockImplementation(async (input) =>
      String(input).includes('/donations/summary')
        ? ok({
            total_donations: 3,
            status_counts: { DRAFT: 2, PENDING_ELIGIBILITY: 1 },
            drafts: 2,
            under_eligibility_review: 1,
            available_quantity: [],
            policy_published: false,
          })
        : ok([]),
    );
    renderWith(me('VERIFIED'));
    expect(await screen.findByTestId('stat-total')).toHaveTextContent('3');
    expect(screen.getByTestId('status-count-DRAFT')).toHaveTextContent('2');
    expect(screen.queryByTestId('status-count-AVAILABLE')).not.toBeInTheDocument();
    expect(screen.getByTestId('no-policy-banner')).toBeInTheDocument();
    expect(await screen.findByTestId('donations-empty')).toBeInTheDocument();
    const headers = fetchMock.mock.calls[0]![1]?.headers as Record<string, string>;
    expect(headers['X-Active-Organization-Id']).toBe('org-1');
  });

  it('does not load donor data for an unverified organization', () => {
    const fetchMock = vi.spyOn(globalThis, 'fetch');
    renderWith(me('PENDING'));
    expect(screen.getByTestId('donor-context-required')).toBeInTheDocument();
    expect(fetchMock).not.toHaveBeenCalled();
  });
});

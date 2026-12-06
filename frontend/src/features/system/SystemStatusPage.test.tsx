import { render, screen, within } from '@testing-library/react';
import userEvent from '@testing-library/user-event';
import { MemoryRouter, Route, Routes } from 'react-router-dom';
import { describe, expect, it, vi } from 'vitest';
import { AppShell } from '../../app/AppShell';
import { AuthContext } from '../auth/authContext';
import { SystemStatusPage } from './SystemStatusPage';

const READY = {
  data: {
    status: 'not_ready',
    environment: 'development',
    checks: {
      database: { status: 'ok' },
      postgis: { status: 'ok', version: '3.3.2' },
      migrations: { status: 'ok', revision: '0001' },
      firebase_auth: { status: 'not_configured', detail: 'FIREBASE_PROJECT_ID is not set' },
    },
  },
  meta: { request_id: 'req-ready' },
};
const HEALTH = {
  data: { status: 'ok', service: 'bhojanmitra-api', version: '0.1.0' },
  meta: { request_id: 'h' },
};

function mockApi() {
  return vi.spyOn(globalThis, 'fetch').mockImplementation(async (input) => {
    const url = String(input);
    const body = url.endsWith('/ready') ? READY : HEALTH;
    return new Response(JSON.stringify(body), { status: url.endsWith('/ready') ? 503 : 200 });
  });
}

function renderShell() {
  return render(
    <AuthContext.Provider
      value={{
        status: 'signed_out',
        firebaseUser: null,
        me: null,
        error: null,
        signOut: async () => undefined,
        reloadMe: async () => undefined,
      }}
    >
      <MemoryRouter initialEntries={['/system']}>
        <Routes>
          <Route element={<AppShell />}>
            <Route path="/system" element={<SystemStatusPage />} />
          </Route>
        </Routes>
      </MemoryRouter>
    </AuthContext.Provider>,
  );
}

describe('SystemStatusPage', () => {
  it('renders real readiness checks returned by the API', async () => {
    mockApi();
    renderShell();
    expect(await screen.findByTestId('status-overall')).toHaveTextContent('NOT READY');
    expect(
      within(screen.getByTestId('status-row-postgis')).getByText('Version 3.3.2'),
    ).toBeInTheDocument();
    expect(screen.getByTestId('status-badge-firebase_auth')).toHaveTextContent('Not configured');
    expect(screen.getByTestId('status-badge-liveness')).toHaveTextContent('OK');
  });

  it('shows an error state when the API is unreachable and recovers on re-check', async () => {
    const spy = vi.spyOn(globalThis, 'fetch').mockRejectedValue(new TypeError('Failed to fetch'));
    renderShell();
    expect(await screen.findByTestId('status-error')).toHaveTextContent('NETWORK_ERROR');
    spy.mockRestore();
    mockApi();
    await userEvent.click(screen.getByTestId('status-refresh-button'));
    expect(await screen.findByTestId('status-overall')).toBeInTheDocument();
  });

  it('shows only public navigation when signed out (role-based nav)', async () => {
    mockApi();
    renderShell();
    expect(screen.getAllByTestId('nav-system-status').length).toBeGreaterThan(0);
    expect(screen.getAllByTestId('nav-sign-in').length).toBeGreaterThan(0);
    expect(screen.queryByTestId('nav-workspace-donor')).not.toBeInTheDocument();
    expect(screen.queryByTestId('nav-admin-verification')).not.toBeInTheDocument();
    await screen.findByTestId('status-overall');
  });
});

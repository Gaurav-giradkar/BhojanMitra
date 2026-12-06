import type { ReactNode } from 'react';
import { Link, Navigate, useLocation } from 'react-router-dom';
import type { Capability, OrgType } from '../../types/api';

const ORG_TYPE_FOR: Partial<Record<Capability, OrgType>> = { donor: 'DONOR', ngo: 'RECIPIENT' };
import { useAuth } from './authContext';

function Panel({
  testId,
  title,
  children,
}: {
  testId: string;
  title: string;
  children: ReactNode;
}) {
  return (
    <div
      className="mx-auto max-w-xl rounded-2xl border border-line bg-card px-6 py-6"
      data-testid={testId}
    >
      <p className="font-display text-xl font-semibold">{title}</p>
      <div className="mt-2 text-sm text-ink-soft">{children}</div>
    </div>
  );
}

/** Frontend guard mirroring backend authorization: identity from Firebase, capabilities from /me. */
export function RequireAuth({
  capability,
  children,
}: {
  capability?: Capability;
  children: ReactNode;
}) {
  const { status, me, error } = useAuth();
  const location = useLocation();

  if (status === 'unconfigured') {
    return (
      <Panel testId="auth-unconfigured" title="Sign-in is not configured">
        The Firebase web configuration is incomplete. See the System status page.
      </Panel>
    );
  }
  if (status === 'loading') {
    return (
      <div className="h-24 animate-pulse rounded-2xl bg-paper-deep" data-testid="auth-loading" />
    );
  }
  if (status === 'signed_out') {
    const next = encodeURIComponent(location.pathname + location.search);
    return <Navigate to={`/sign-in?next=${next}`} replace />;
  }
  if (status === 'error' || !me) {
    return (
      <Panel
        testId="auth-error"
        title={error?.status === 403 ? 'Access blocked' : 'Could not load your account'}
      >
        {error?.message ?? 'Unknown error'}{' '}
        {error?.code && <code className="font-mono">({error.code})</code>}
      </Panel>
    );
  }
  if (capability && !me.capabilities[capability]) {
    const orgType = ORG_TYPE_FOR[capability];
    const pending = me.memberships.find(
      (m) =>
        m.status === 'ACTIVE' &&
        m.organization_type === orgType &&
        m.verification_status === 'PENDING_VERIFICATION',
    );
    return (
      <Panel
        testId={`no-capability-${capability}`}
        title="You don't have access to this workspace yet"
      >
        {pending ? (
          <>
            <span className="font-semibold text-ink">{pending.organization_display_name}</span> is
            awaiting administrator verification. This workspace unlocks once it is verified.{' '}
            <Link
              to={`/organizations/${pending.organization_id}`}
              className="font-semibold underline"
              data-testid="no-capability-status-link"
            >
              View status
            </Link>
          </>
        ) : (
          <>
            Access requires a verified organization of this type, an active volunteer profile or a
            platform Admin grant.{' '}
            {orgType && (
              <Link
                to="/organizations/new"
                className="font-semibold underline"
                data-testid="no-capability-register-link"
              >
                Register an organization
              </Link>
            )}
          </>
        )}
      </Panel>
    );
  }
  return <>{children}</>;
}

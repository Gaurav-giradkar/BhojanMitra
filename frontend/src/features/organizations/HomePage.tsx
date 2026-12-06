import { ArrowRight, Plus } from 'lucide-react';
import { Link } from 'react-router-dom';
import { Badge, ReviewStateBadge } from '../../components/ui/Badge';
import { ORG_TYPE_LABEL } from '../../components/ui/labels';
import { Button } from '../../components/ui/Button';
import { PageHeader } from '../../components/ui/PageHeader';
import { Card, EmptyState } from '../../components/ui/Surface';
import { useApiQuery } from '../../lib/useApi';
import type { MeMembership, Organization } from '../../types/api';
import { useAuth } from '../auth/authContext';

function orgTone(m: MeMembership) {
  if (m.operational_status === 'SUSPENDED') return { tone: 'danger' as const, label: 'Suspended' };
  if (m.verification_status === 'VERIFIED') return { tone: 'success' as const, label: 'Verified' };
  if (m.verification_status === 'REJECTED') return { tone: 'danger' as const, label: 'Rejected' };
  return { tone: 'pending' as const, label: 'Pending verification' };
}

function AdminQueueCard() {
  const pending = useApiQuery<Organization[]>(
    '/admin/organizations?review_state=PENDING_VERIFICATION&page_size=1',
  );
  const provided = useApiQuery<Organization[]>(
    '/admin/organizations?review_state=INFORMATION_PROVIDED&page_size=1',
  );
  const count = (pending.meta?.total ?? 0) + (provided.meta?.total ?? 0);
  return (
    <Card title="Organization verification" testId="home-admin-card">
      <p className="text-sm text-ink-soft">
        {pending.loading || provided.loading ? (
          'Loading queue…'
        ) : (
          <>
            <span
              className="font-display text-2xl font-bold text-ink"
              data-testid="home-admin-pending-count"
            >
              {count}
            </span>{' '}
            awaiting a decision (pending + information provided)
          </>
        )}
      </p>
      <Link
        to="/admin/organizations"
        className="mt-3 inline-flex items-center gap-1 text-sm font-semibold underline-offset-4 hover:underline"
        data-testid="home-admin-queue-link"
      >
        Open verification queue <ArrowRight size={14} />
      </Link>
    </Card>
  );
}

export function HomePage() {
  const { me } = useAuth();
  if (!me) return null;
  const orgs = me.memberships.filter((m) => m.status === 'ACTIVE');
  const register = (
    <Link to="/organizations/new">
      <Button icon={<Plus size={16} />} data-testid="home-register-org-button">
        Register organization
      </Button>
    </Link>
  );
  return (
    <div data-testid="home-page">
      <PageHeader
        title={`Welcome, ${me.user.display_name}`}
        description="Your organizations and the next step for each."
        action={orgs.length > 0 && register}
      />
      <div className="grid gap-6 lg:grid-cols-[1fr_340px]">
        <div className="space-y-4">
          {orgs.length === 0 ? (
            <EmptyState title="No organization yet" action={register} testId="home-empty-orgs">
              Register a donor business or a recipient NGO. An administrator verifies it before food
              can be donated or received.
            </EmptyState>
          ) : (
            orgs.map((m) => {
              const s = orgTone(m);
              return (
                <Link
                  key={m.id}
                  to={`/organizations/${m.organization_id}`}
                  data-testid={`home-org-${m.organization_id}`}
                  className="flex items-center justify-between gap-4 rounded-xl border border-line bg-card px-5 py-4 transition-colors hover:border-ink/30"
                >
                  <div className="min-w-0">
                    <p className="truncate font-semibold">{m.organization_display_name}</p>
                    <p className="text-sm text-ink-soft">
                      {ORG_TYPE_LABEL[m.organization_type]} · {m.membership_role.toLowerCase()}
                    </p>
                  </div>
                  {m.review_state ? (
                    <ReviewStateBadge
                      state={m.review_state}
                      testId={`home-org-state-${m.organization_id}`}
                    />
                  ) : (
                    <Badge
                      tone={s.tone}
                      label={s.label}
                      code={`${m.verification_status}/${m.operational_status}`}
                    />
                  )}
                </Link>
              );
            })
          )}
        </div>
        {me.capabilities.admin && <AdminQueueCard />}
      </div>
    </div>
  );
}

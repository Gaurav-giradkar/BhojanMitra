import { ArrowRight, Plus } from 'lucide-react';
import { Link } from 'react-router-dom';
import { Button } from '../../components/ui/Button';
import { PageHeader } from '../../components/ui/PageHeader';
import { Banner, Card, EmptyState, ErrorState, Skeleton } from '../../components/ui/Surface';
import { useApiQuery } from '../../lib/useApi';
import { ConnectionsCard } from '../allocations/ConnectionsCard';
import { DonationRows, DonationStatusBadge } from './DonationBits';
import { DonorGate } from './DonorGate';
import { ALL_STATUSES, qtyText } from './labels';
import type { DonationRow, DonorSummary } from './types';

export const CreateDonationButton = () => (
  <Link to="/donor/donations/new">
    <Button icon={<Plus size={16} />} data-testid="create-donation-button">
      Create donation
    </Button>
  </Link>
);

function Stat({ label, value, testId }: { label: string; value: string | number; testId: string }) {
  return (
    <div className="rounded-xl border border-line bg-card px-5 py-4">
      <p className="text-xs font-semibold uppercase tracking-wider text-ink-soft">{label}</p>
      <p className="mt-1 font-display text-3xl font-bold" data-testid={testId}>
        {value}
      </p>
    </div>
  );
}

function SummaryBlock({ s }: { s: DonorSummary }) {
  const present = ALL_STATUSES.filter((st) => (s.status_counts[st] ?? 0) > 0);
  return (
    <div className="space-y-4">
      <div className="grid gap-3 sm:grid-cols-2 lg:grid-cols-4">
        <Stat label="Total donations" value={s.total_donations} testId="stat-total" />
        <Stat label="Drafts" value={s.drafts} testId="stat-drafts" />
        <Stat
          label="Awaiting eligibility"
          value={s.under_eligibility_review}
          testId="stat-under-review"
        />
        <Stat label="Available now" value={qtyText(s.available_quantity)} testId="stat-available" />
      </div>
      {present.length > 0 && (
        <Card title="By status" testId="status-counts">
          <div className="flex flex-wrap gap-2">
            {present.map((st) => (
              <Link
                key={st}
                to={`/donor/donations?status=${st}`}
                className="flex items-center gap-2 rounded-lg border border-line px-3 py-1.5 text-sm hover:bg-paper-deep"
                data-testid={`status-count-${st}`}
              >
                <DonationStatusBadge status={st} />
                <span className="font-semibold">{s.status_counts[st]}</span>
              </Link>
            ))}
          </div>
        </Card>
      )}
    </div>
  );
}

function Dashboard({ orgId, orgName }: { orgId: string; orgName: string }) {
  const summary = useApiQuery<DonorSummary>('/donations/summary', orgId);
  const recent = useApiQuery<DonationRow[]>('/donations?page_size=5', orgId);
  return (
    <div data-testid="donor-dashboard">
      <PageHeader
        title="Donor dashboard"
        description={`Acting as ${orgName}. Figures come straight from your organization's records.`}
        action={<CreateDonationButton />}
      />
      <div className="space-y-6">
        {summary.loading && <Skeleton rows={2} />}
        {summary.error && <ErrorState error={summary.error} onRetry={summary.reload} />}
        {summary.data && !summary.data.policy_published && (
          <Banner
            tone="info"
            title="No eligibility policy is published yet"
            testId="no-policy-banner"
          >
            You can create and submit donations, but they stay “Awaiting eligibility check” and
            cannot become available until an administrator publishes a policy.
          </Banner>
        )}
        {summary.data && <SummaryBlock s={summary.data} />}
        <ConnectionsCard orgId={orgId} />
        <section>
          <div className="mb-3 flex items-center justify-between">
            <h2 className="font-display text-xl font-semibold">Recent donations</h2>
            <Link
              to="/donor/donations"
              className="inline-flex items-center gap-1 text-sm font-semibold hover:underline"
              data-testid="view-all-donations-link"
            >
              View all <ArrowRight size={14} />
            </Link>
          </div>
          {recent.loading && <Skeleton rows={3} />}
          {recent.error && <ErrorState error={recent.error} onRetry={recent.reload} />}
          {recent.data?.length === 0 && (
            <EmptyState
              title="No donations yet"
              action={<CreateDonationButton />}
              testId="donations-empty"
            >
              Register surplus food with its quantity, timings and pickup address. It is checked
              against the published eligibility policy when you submit it.
            </EmptyState>
          )}
          {!!recent.data?.length && <DonationRows rows={recent.data} />}
        </section>
      </div>
    </div>
  );
}

export function DonorDashboardPage() {
  return <DonorGate>{(orgId, orgName) => <Dashboard orgId={orgId} orgName={orgName} />}</DonorGate>;
}

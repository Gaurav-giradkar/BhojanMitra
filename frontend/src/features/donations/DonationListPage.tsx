import { Search } from 'lucide-react';
import { useState } from 'react';
import { useSearchParams } from 'react-router-dom';
import { Button } from '../../components/ui/Button';
import { SelectField, TextField } from '../../components/ui/Field';
import { PageHeader } from '../../components/ui/PageHeader';
import { EmptyState, ErrorState, Skeleton } from '../../components/ui/Surface';
import { useApiQuery } from '../../lib/useApi';
import { DonationRows } from './DonationBits';
import { CreateDonationButton } from './DonorDashboardPage';
import { DonorGate } from './DonorGate';
import { ALL_STATUSES, DONATION_STATUS } from './labels';
import type { DonationRow } from './types';

const PAGE_SIZE = 20;

function Filters() {
  const [params, setParams] = useSearchParams();
  const [q, setQ] = useState(params.get('q') ?? '');
  const update = (patch: Record<string, string>) => {
    const next = new URLSearchParams(params);
    Object.entries(patch).forEach(([k, v]) => (v ? next.set(k, v) : next.delete(k)));
    next.delete('page');
    setParams(next);
  };
  return (
    <form
      className="mb-5 grid gap-3 sm:grid-cols-[220px_1fr_auto] sm:items-end"
      onSubmit={(e) => {
        e.preventDefault();
        update({ q: q.trim() });
      }}
    >
      <SelectField
        label="Status"
        value={params.get('status') ?? ''}
        onChange={(e) => update({ status: e.target.value })}
        data-testid="donation-status-filter"
      >
        <option value="">All statuses</option>
        {ALL_STATUSES.map((s) => (
          <option key={s} value={s}>
            {DONATION_STATUS[s].label}
          </option>
        ))}
      </SelectField>
      <TextField
        label="Search"
        placeholder="Reference or food description"
        value={q}
        maxLength={100}
        onChange={(e) => setQ(e.target.value)}
        data-testid="donation-search-input"
      />
      <Button
        type="submit"
        variant="secondary"
        icon={<Search size={16} />}
        data-testid="donation-search-button"
      >
        Search
      </Button>
    </form>
  );
}

function List({ orgId }: { orgId: string }) {
  const [params, setParams] = useSearchParams();
  const page = Math.max(1, Number(params.get('page') ?? 1) || 1);
  const qs = new URLSearchParams({ page: String(page), page_size: String(PAGE_SIZE) });
  if (params.get('status')) qs.set('status', params.get('status')!);
  if (params.get('q')) qs.set('q', params.get('q')!);
  const list = useApiQuery<DonationRow[]>(`/donations?${qs}`, orgId);
  const total = list.meta?.total ?? 0;
  const pages = Math.max(1, Math.ceil(total / PAGE_SIZE));
  const go = (p: number) => {
    const next = new URLSearchParams(params);
    next.set('page', String(p));
    setParams(next);
  };
  return (
    <div data-testid="donation-list-page">
      <PageHeader
        title="Donations"
        crumbs={[{ label: 'Donor', to: '/donor' }, { label: 'Donations' }]}
        description="Every donation registered by your organization."
        action={<CreateDonationButton />}
      />
      <Filters />
      {list.loading && <Skeleton rows={5} />}
      {list.error && <ErrorState error={list.error} onRetry={list.reload} />}
      {list.data?.length === 0 && (
        <EmptyState title="No donations match" testId="donation-list-empty">
          {params.get('status') || params.get('q')
            ? 'Try a different status or search.'
            : 'Create your first donation to get started.'}
        </EmptyState>
      )}
      {!!list.data?.length && (
        <>
          <DonationRows rows={list.data} />
          <div className="mt-4 flex items-center justify-between text-sm text-ink-soft">
            <span data-testid="donation-list-total">
              {total} donation{total === 1 ? '' : 's'} · page {page} of {pages}
            </span>
            <div className="flex gap-2">
              <Button
                variant="secondary"
                size="sm"
                disabled={page <= 1}
                onClick={() => go(page - 1)}
                data-testid="donation-list-prev"
              >
                Previous
              </Button>
              <Button
                variant="secondary"
                size="sm"
                disabled={page >= pages}
                onClick={() => go(page + 1)}
                data-testid="donation-list-next"
              >
                Next
              </Button>
            </div>
          </div>
        </>
      )}
    </div>
  );
}

export function DonationListPage() {
  return <DonorGate>{(orgId) => <List orgId={orgId} />}</DonorGate>;
}

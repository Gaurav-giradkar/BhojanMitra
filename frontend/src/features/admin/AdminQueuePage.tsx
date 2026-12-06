import { Search } from 'lucide-react';
import { useState } from 'react';
import { Link, useSearchParams } from 'react-router-dom';
import { ReviewStateBadge } from '../../components/ui/Badge';
import { ORG_TYPE_LABEL, REVIEW_STATE } from '../../components/ui/labels';
import { Button } from '../../components/ui/Button';
import { PageHeader } from '../../components/ui/PageHeader';
import { EmptyState, ErrorState, Skeleton } from '../../components/ui/Surface';
import { useApiQuery } from '../../lib/useApi';
import type { Organization, ReviewState } from '../../types/api';

const TABS: { id: ReviewState | ''; label: string }[] = [
  { id: 'PENDING_VERIFICATION', label: 'Pending' },
  { id: 'INFORMATION_PROVIDED', label: 'Info provided' },
  { id: 'INFORMATION_REQUESTED', label: 'Info requested' },
  { id: 'VERIFIED_ACTIVE', label: 'Verified' },
  { id: 'SUSPENDED', label: 'Suspended' },
  { id: 'REJECTED', label: 'Rejected' },
  { id: '', label: 'All' },
];

function age(iso: string): string {
  const h = Math.floor((Date.now() - new Date(iso).getTime()) / 3_600_000);
  return h < 1 ? '<1 h' : h < 48 ? `${h} h` : `${Math.floor(h / 24)} d`;
}

const NEXT_ACTION: Partial<Record<ReviewState, string>> = {
  PENDING_VERIFICATION: 'Review',
  INFORMATION_PROVIDED: 'Re-review',
  INFORMATION_REQUESTED: 'Waiting on organization',
  VERIFIED_ACTIVE: 'Suspend if needed',
  SUSPENDED: 'Reinstate if resolved',
};

export function AdminQueuePage() {
  const [params, setParams] = useSearchParams();
  const state = (params.has('state') ? params.get('state') : 'PENDING_VERIFICATION') as
    ReviewState | '';
  const type = params.get('type') ?? '';
  const page = Number(params.get('page') ?? '1');
  const [q, setQ] = useState(params.get('q') ?? '');
  const qs = new URLSearchParams({ page: String(page), page_size: '20', sort_order: 'asc' });
  if (state) qs.set('review_state', state);
  if (type) qs.set('organization_type', type);
  if (params.get('q')) qs.set('q', params.get('q')!);
  const list = useApiQuery<Organization[]>(`/admin/organizations?${qs}`);
  const update = (patch: Record<string, string>) => {
    const p = new URLSearchParams(params);
    Object.entries(patch).forEach(([k, v]) => p.set(k, v));
    if (!('page' in patch)) p.set('page', '1');
    setParams(p);
  };
  const total = list.meta?.total ?? 0;
  const pages = Math.max(1, Math.ceil(total / 20));

  return (
    <div data-testid="admin-queue-page">
      <PageHeader
        title="Organization verification"
        crumbs={[{ label: 'Admin' }, { label: 'Verification queue' }]}
        description="Oldest registrations first. Approve only after the required organization checks are complete."
      />
      <div className="mb-4 flex flex-wrap gap-2" role="tablist" aria-label="Filter by status">
        {TABS.map((t) => (
          <button
            key={t.label}
            role="tab"
            aria-selected={state === t.id}
            onClick={() => update({ state: t.id })}
            data-testid={`queue-tab-${t.id || 'all'}`}
            className={`rounded-full border px-3 py-1.5 text-sm font-medium ${state === t.id ? 'border-ink bg-ink text-paper' : 'border-line bg-card hover:bg-paper-deep'}`}
          >
            {t.label}
          </button>
        ))}
      </div>
      <form
        className="mb-5 flex flex-col gap-3 sm:flex-row"
        onSubmit={(e) => {
          e.preventDefault();
          update({ q });
        }}
      >
        <label className="relative flex-1">
          <span className="sr-only">Search organizations</span>
          <Search size={16} className="absolute left-3 top-3 text-ink-soft" aria-hidden />
          <input
            value={q}
            onChange={(e) => setQ(e.target.value)}
            placeholder="Search name or city"
            data-testid="queue-search-input"
            className="w-full rounded-lg border border-line bg-white py-2.5 pl-9 pr-3 text-sm outline-none focus:border-turmeric"
          />
        </label>
        <select
          value={type}
          onChange={(e) => update({ type: e.target.value })}
          aria-label="Organization type"
          data-testid="queue-type-filter"
          className="rounded-lg border border-line bg-white px-3 py-2.5 text-sm"
        >
          <option value="">All types</option>
          <option value="DONOR">Donor</option>
          <option value="RECIPIENT">NGO / Recipient</option>
        </select>
        <Button type="submit" variant="secondary">
          Search
        </Button>
      </form>

      {list.loading ? (
        <Skeleton rows={5} />
      ) : list.error ? (
        <ErrorState error={list.error} onRetry={list.reload} />
      ) : !list.data?.length ? (
        <EmptyState title="Nothing in this queue" testId="queue-empty">
          {state
            ? `No organizations are currently "${REVIEW_STATE[state].label}".`
            : 'No organizations match.'}
        </EmptyState>
      ) : (
        <>
          <div className="hidden overflow-hidden rounded-xl border border-line bg-card md:block">
            <table className="w-full text-left text-sm" data-testid="queue-table">
              <thead className="bg-paper-deep text-xs uppercase tracking-wider text-ink-soft">
                <tr>
                  <th className="px-4 py-3">Organization</th>
                  <th className="px-4 py-3">Type</th>
                  <th className="px-4 py-3">City</th>
                  <th className="px-4 py-3">Status</th>
                  <th className="px-4 py-3">Age</th>
                  <th className="px-4 py-3">Next action</th>
                </tr>
              </thead>
              <tbody className="divide-y divide-line/70">
                {list.data.map((o) => (
                  <tr key={o.id} className="hover:bg-paper-deep/50">
                    <td className="px-4 py-3">
                      <Link
                        to={`/admin/organizations/${o.id}`}
                        className="font-semibold hover:underline"
                        data-testid={`queue-row-${o.id}`}
                      >
                        {o.display_name}
                      </Link>
                      <p className="text-xs text-ink-soft">{o.legal_name}</p>
                    </td>
                    <td className="px-4 py-3">{ORG_TYPE_LABEL[o.organization_type]}</td>
                    <td className="px-4 py-3">{o.address.city}</td>
                    <td className="px-4 py-3">
                      <ReviewStateBadge state={o.review_state} />
                    </td>
                    <td className="px-4 py-3 font-mono text-xs">{age(o.created_at)}</td>
                    <td className="px-4 py-3 text-ink-soft">
                      {NEXT_ACTION[o.review_state] ?? '—'}
                    </td>
                  </tr>
                ))}
              </tbody>
            </table>
          </div>
          <ul className="space-y-3 md:hidden">
            {list.data.map((o) => (
              <li key={o.id}>
                <Link
                  to={`/admin/organizations/${o.id}`}
                  className="block rounded-xl border border-line bg-card p-4"
                  data-testid={`queue-card-${o.id}`}
                >
                  <div className="flex items-start justify-between gap-3">
                    <p className="font-semibold">{o.display_name}</p>
                    <ReviewStateBadge state={o.review_state} />
                  </div>
                  <p className="mt-1 text-sm text-ink-soft">
                    {ORG_TYPE_LABEL[o.organization_type]} · {o.address.city} · {age(o.created_at)}
                  </p>
                </Link>
              </li>
            ))}
          </ul>
          <div className="mt-4 flex items-center justify-between text-sm text-ink-soft">
            <span data-testid="queue-total">
              {total} organization{total === 1 ? '' : 's'}
            </span>
            <div className="flex items-center gap-2">
              <Button
                size="sm"
                variant="secondary"
                disabled={page <= 1}
                onClick={() => update({ page: String(page - 1) })}
              >
                Previous
              </Button>
              <span>
                Page {page} of {pages}
              </span>
              <Button
                size="sm"
                variant="secondary"
                disabled={page >= pages}
                onClick={() => update({ page: String(page + 1) })}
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

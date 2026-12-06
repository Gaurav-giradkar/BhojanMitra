import { ArrowRight } from 'lucide-react';
import { useState } from 'react';
import { Button } from '../../components/ui/Button';
import { ReasonDialog } from './actions';
import { useAction } from './useAction';
import { ReservedItemsLine } from './ReservedItemsLine';
import { AdminLogistics } from '../logistics/AdminLogistics';
import { LegacyProvenancePanel } from './LegacyProvenancePanel';
import { CompatibilityPanel } from './CompatibilityPanel';
import { Link, useLocation } from 'react-router-dom';
import { Badge } from '../../components/ui/Badge';
import { PageHeader } from '../../components/ui/PageHeader';
import { Banner, Card, EmptyState, ErrorState, Skeleton } from '../../components/ui/Surface';
import { useApiQuery, type QueryState } from '../../lib/useApi';
import { fmtDate, qtyText } from '../donations/labels';
import {
  ALLOC_LABEL,
  ALLOC_TONE,
  COORDINATION,
  type Allocation,
  type MatchableDonation,
  type NgoRequest,
  type Overview,
} from './types';

const n = (v: string) => Number(v).toString();

function Metric({
  label,
  value,
  to,
  testId,
}: {
  label: string;
  value: number;
  to?: string;
  testId: string;
}) {
  const body = (
    <div className="rounded-xl border border-line bg-card px-5 py-4 transition-colors hover:border-ink/30">
      <p className="text-xs font-semibold uppercase tracking-wider text-ink-soft">{label}</p>
      <p className="mt-1 font-display text-3xl font-bold" data-testid={testId}>
        {value}
      </p>
    </div>
  );
  return to ? <Link to={to}>{body}</Link> : body;
}

function Section<T>({
  title,
  q,
  empty,
  render,
  link,
  testId,
}: {
  title: string;
  q: QueryState<T[]>;
  empty: string;
  render: (x: T) => React.ReactNode;
  link?: { to: string; label: string };
  testId: string;
}) {
  return (
    <Card
      title={title}
      testId={testId}
      actions={
        link && (
          <Link
            to={link.to}
            className="inline-flex items-center gap-1 text-sm font-semibold hover:underline"
          >
            {link.label} <ArrowRight size={14} />
          </Link>
        )
      }
    >
      {q.loading && !q.data && <Skeleton rows={2} />}
      {q.error && <ErrorState error={q.error} onRetry={q.reload} />}
      {q.data?.length === 0 && <EmptyState title={empty} />}
      {!!q.data?.length && (
        <ul className="-mx-5 -my-4 divide-y divide-line/70">{q.data.slice(0, 8).map(render)}</ul>
      )}
    </Card>
  );
}

function WithdrawButton({ a, onDone }: { a: Allocation; onDone: () => void }) {
  const [open, setOpen] = useState(false);
  const act = useAction();
  return (
    <>
      <Button
        size="sm"
        variant="secondary"
        onClick={() => setOpen(true)}
        data-testid={`admin-withdraw-${a.id}`}
      >
        Withdraw
      </Button>
      <ReasonDialog
        open={open}
        title={`Withdraw offer for ${a.donation.reference}?`}
        confirmLabel="Withdraw offer"
        onClose={() => setOpen(false)}
        busy={act.busy}
        err={act.err}
        testId="admin-withdraw-dialog"
        onConfirm={(reason) =>
          void act.run(`/admin/allocations/${a.id}/withdraw`, { body: { reason } }, () => {
            setOpen(false);
            onDone();
          })
        }
      />
    </>
  );
}

const AllocRow = ({ a, onChange }: { a: Allocation; onChange?: () => void }) => (
  <li
    className="flex flex-wrap items-center gap-3 px-5 py-3 text-sm"
    data-testid={`admin-allocation-${a.id}`}
  >
    <div className="min-w-0 flex-1">
      <p className="font-semibold">
        {a.donation.reference} → {a.recipient_organization_name} · {n(a.quantity_value)}{' '}
        {a.unit_code}
      </p>
      <p className="text-ink-soft">
        {a.donor_organization_name} · offered {fmtDate(a.created_at)}
        {a.decision_reason ? ` · “${a.decision_reason}”` : ''}
      </p>
      <ReservedItemsLine a={a} />
    </div>
    <Badge tone={ALLOC_TONE[a.status]} label={ALLOC_LABEL[a.status]} code={a.status} />
    {a.status === 'OFFERED' && onChange && <WithdrawButton a={a} onDone={onChange} />}
    {a.connection_id && (
      <Link to={`/connections/${a.connection_id}`} className="font-semibold underline">
        {COORDINATION[a.coordination_status!]}
      </Link>
    )}
  </li>
);

export function AdminOperationsPage() {
  const notice = (useLocation().state as { notice?: string } | null)?.notice;
  const ov = useApiQuery<Overview>('/admin/operations/overview');
  const donations = useApiQuery<MatchableDonation[]>('/admin/matching/donations');
  const requests = useApiQuery<NgoRequest[]>('/admin/ngo-requests?status=OPEN');
  const offered = useApiQuery<Allocation[]>('/admin/allocations?status=OFFERED');
  const accepted = useApiQuery<Allocation[]>('/admin/allocations?status=ACCEPTED');
  const o = ov.data;
  return (
    <div className="space-y-6" data-testid="admin-operations-page">
      <PageHeader
        title="Operations"
        description="Live figures from the database. Verification, eligibility and allocation are separate decisions."
      />
      {notice === 'offered' && (
        <Banner
          tone="success"
          title="Offer authorized. The NGO has been notified."
          testId="admin-offer-notice"
        />
      )}
      {ov.error && <ErrorState error={ov.error} onRetry={ov.reload} />}
      {o && (
        <div className="grid gap-3 sm:grid-cols-4 lg:grid-cols-8">
          <Metric
            label="Orgs to verify"
            value={o.organizations_pending_verification}
            to="/admin/organizations"
            testId="metric-orgs"
          />
          <Metric
            label="Eligibility reviews"
            value={o.eligibility_reviews_open}
            to="/admin/eligibility"
            testId="metric-reviews"
          />
          <Metric
            label="Matchable donations"
            value={o.matchable_donations}
            testId="metric-matchable"
          />
          <Metric label="Open NGO requests" value={o.open_ngo_requests} testId="metric-requests" />
          <Metric
            label="Awaiting NGO"
            value={o.offers_pending_ngo_decision}
            testId="metric-offered"
          />
          <Metric label="Accepted" value={o.accepted_allocations} testId="metric-accepted" />
          <Metric label="Expired offers" value={o.offers_expired} testId="metric-expired" />
          <Metric label="Withdrawn offers" value={o.offers_withdrawn} testId="metric-withdrawn" />
        </div>
      )}
      <div className="grid gap-6 lg:grid-cols-2">
        <Section
          title="Eligible donations to match"
          q={donations}
          empty="Nothing to match"
          testId="admin-matchable"
          render={(d) => (
            <li key={d.id}>
              <Link
                to={`/admin/matching/${d.id}`}
                className="block px-5 py-3 text-sm hover:bg-paper-deep/50"
                data-testid={`admin-match-${d.id}`}
              >
                <p className="font-semibold">
                  {d.reference} · {d.food_description} · {d.donor_organization_name}
                </p>
                <p className="text-ink-soft">
                  Unallocated {qtyText(d.remaining)} · {d.pickup_city} · until{' '}
                  {fmtDate(d.available_until)}
                </p>
              </Link>
            </li>
          )}
        />
        <Section
          title="Open NGO requests"
          q={requests}
          empty="No open requests"
          testId="admin-requests"
          render={(r) => (
            <li key={r.id} className="px-5 py-3 text-sm" data-testid={`admin-request-${r.id}`}>
              <p className="font-semibold">
                {r.recipient_organization_name} · {n(r.remaining_quantity)} of {n(r.quantity_value)}{' '}
                {r.unit_code} open
              </p>
              <p className="text-ink-soft">
                {r.food_category_code} · needed by {fmtDate(r.required_by)}
              </p>
            </li>
          )}
        />
        <Section
          title="Offers awaiting NGO decision"
          q={offered}
          empty="No pending offers"
          testId="admin-offered"
          render={(a) => (
            <AllocRow
              key={a.id}
              a={a}
              onChange={() => (offered.reload(), ov.reload(), donations.reload())}
            />
          )}
        />
        <Section
          title="Accepted allocations"
          q={accepted}
          empty="No accepted allocations"
          testId="admin-accepted"
          render={(a) => <AllocRow key={a.id} a={a} />}
        />
      </div>
      <LegacyProvenancePanel />
      <CompatibilityPanel />
      <AdminLogistics />
      <p className="text-sm">
        <Link
          className="font-semibold underline"
          to="/admin/eligibility"
          data-testid="admin-eligibility-link"
        >
          Eligibility review queue
        </Link>{' '}
        ·{' '}
        <Link className="font-semibold underline" to="/admin/organizations">
          Organization verification queue
        </Link>
      </p>
    </div>
  );
}

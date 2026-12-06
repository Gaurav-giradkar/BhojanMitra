import { useLocation, useParams } from 'react-router-dom';
import { PageHeader } from '../../components/ui/PageHeader';
import { Banner, Card, ErrorState, Skeleton } from '../../components/ui/Surface';
import { useApiQuery } from '../../lib/useApi';
import { DonationActions } from './DonationActions';
import { DonationStatusBadge } from './DonationBits';
import { DonorGate } from './DonorGate';
import { EligibilityPanel, Timeline } from './EligibilityPanel';
import { InfoRequestCard } from './InfoRequestCard';
import { ITEM_FIELD_LABEL, NEXT_ACTION, fmtDate, openRequest, qtyText } from './labels';
import { PhotosSection } from './PhotosSection';
import type { DonationDetail } from './types';

function Row({ label, children }: { label: string; children: React.ReactNode }) {
  return (
    <div className="grid gap-1 py-2 text-sm sm:grid-cols-[180px_1fr]">
      <dt className="text-ink-soft">{label}</dt>
      <dd>{children}</dd>
    </div>
  );
}

function Overview({ d }: { d: DonationDetail }) {
  const a = d.pickup_address;
  return (
    <Card title="Pickup" testId="donation-overview">
      <dl className="divide-y divide-line/60">
        <Row label="Total quantity">{qtyText(d.quantities)}</Row>
        <Row label="Available">
          {fmtDate(d.available_from)} – {fmtDate(d.available_until)}
        </Row>
        <Row label="Address">
          {[a.line1, a.line2, a.locality, a.city, a.region, a.postal_code, a.country_code]
            .filter(Boolean)
            .join(', ')}
        </Row>
        {d.pickup_location && (
          <Row label="Location">
            {d.pickup_location.latitude}, {d.pickup_location.longitude}
          </Row>
        )}
        <Row label="Description / instructions">{d.donor_notes ?? '—'}</Row>
        <Row label="Submitted">{fmtDate(d.submitted_at)}</Row>
      </dl>
    </Card>
  );
}

function Items({ d }: { d: DonationDetail }) {
  return (
    <Card title={`Food items (${d.items.length})`} testId="donation-items">
      <ol className="space-y-3">
        {d.items.map((it, i) => (
          <li
            key={it.id}
            className="rounded-lg border border-line/70 px-4 py-3 text-sm"
            data-testid={`detail-item-${i}`}
          >
            <p className="font-semibold">
              {i + 1}. {it.food_description}
            </p>
            <p className="text-ink-soft">
              {it.food_category_code} · {Number(it.quantity_value)} {it.unit_code}
            </p>
            <p className="mt-1 text-ink-soft">
              {ITEM_FIELD_LABEL.prepared_at}: {fmtDate(it.prepared_at)} ·{' '}
              {ITEM_FIELD_LABEL.declared_use_by_at}: {fmtDate(it.declared_use_by_at)}
            </p>
            {it.handling_notes && <p className="mt-1">{it.handling_notes}</p>}
          </li>
        ))}
      </ol>
    </Card>
  );
}

const NOTICE: Record<string, string> = {
  saved: 'Draft saved.',
  submitted: 'Donation submitted. The status below is what the server decided.',
};

function Detail({ orgId, id }: { orgId: string; id: string }) {
  const q = useApiQuery<DonationDetail>(`/donations/${id}`, orgId);
  const notice = (useLocation().state as { notice?: string } | null)?.notice;
  if (q.loading && !q.data) return <Skeleton rows={6} />;
  if (q.error) return <ErrorState error={q.error} onRetry={q.reload} />;
  const d = q.data!;
  const req = openRequest(d);
  return (
    <div data-testid="donation-detail-page">
      <PageHeader
        title={`${d.reference} · ${d.food_description ?? 'Donation'}`}
        crumbs={[
          { label: 'Donor', to: '/donor' },
          { label: 'Donations', to: '/donor/donations' },
          { label: d.reference },
        ]}
        description={
          <span className="flex flex-wrap items-center gap-2">
            <DonationStatusBadge status={d.status} testId="donation-status" />
            <span data-testid="donation-next-action">{NEXT_ACTION[d.next_action]}</span>
          </span>
        }
      />
      <div className="space-y-6">
        {notice && NOTICE[notice] && (
          <Banner tone="success" title={NOTICE[notice]} testId="donation-notice" />
        )}
        <DonationActions d={d} orgId={orgId} onChange={q.reload} />
        {req && <InfoRequestCard d={d} req={req} orgId={orgId} onDone={q.reload} />}
        <div className="grid gap-6 lg:grid-cols-[1fr_380px]">
          <div className="space-y-6">
            <Items d={d} />
            <EligibilityPanel d={d} />
            <PhotosSection d={d} orgId={orgId} onChange={q.reload} />
          </div>
          <div className="space-y-6">
            <Overview d={d} />
            <Timeline d={d} />
          </div>
        </div>
      </div>
    </div>
  );
}

export function DonationDetailPage() {
  const { id } = useParams();
  return <DonorGate>{(orgId) => <Detail orgId={orgId} id={id!} />}</DonorGate>;
}

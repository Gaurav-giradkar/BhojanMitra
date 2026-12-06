import { useState } from 'react';
import { useNavigate, useParams } from 'react-router-dom';
import { Badge } from '../../components/ui/Badge';
import { Button } from '../../components/ui/Button';
import { SelectField, TextAreaField, TextField } from '../../components/ui/Field';
import { PageHeader } from '../../components/ui/PageHeader';
import { Banner, Card, EmptyState, ErrorState, Skeleton } from '../../components/ui/Surface';
import { newIdempotencyKey, useApiQuery } from '../../lib/useApi';
import { fmtDate, qtyText } from '../donations/labels';
import { ErrorBanner } from './actions';
import { useAction } from './useAction';
import {
  bucketItems,
  fromMilli,
  ItemReservationPicker,
  suggest,
  toMilli,
} from './ItemReservationPicker';
import type { Candidate, ItemAvailability, MatchableDonation } from './types';

const n = (v: string) => Number(v).toString();

function OfferForm({
  c,
  donationId,
  items,
}: {
  c: Candidate;
  donationId: string;
  items: ItemAvailability[];
}) {
  const navigate = useNavigate();
  const pool = bucketItems(items, c.donation_category_code, c.unit_code);
  const [win, setWin] = useState(c.capacity_windows[0]?.id ?? '');
  const [qty, setQty] = useState(n(c.max_offer_quantity));
  const [picked, setPicked] = useState(() => suggest(pool, n(c.max_offer_quantity)));
  const [confirmed, setConfirmed] = useState(false);
  const [reason, setReason] = useState('');
  const [key] = useState(newIdempotencyKey);
  const act = useAction();
  if (!c.capacity_windows.length)
    return (
      <p className="text-sm text-chili" data-testid={`candidate-no-window-${c.id}`}>
        No receiving-capacity window fits this pickup time and unit — cannot be offered.
      </p>
    );
  const chosen = Object.entries(picked).filter(([, v]) => v.trim() && Number(v) > 0);
  const total = fromMilli(chosen.reduce((s, [, v]) => s + toMilli(v), 0));
  const body = {
    donation_id: donationId,
    request_id: c.id,
    capacity_window_id: win,
    quantity_value: total,
    donation_category_code: c.donation_category_code,
    items: chosen.map(([id, v]) => ({ donation_item_id: id, quantity_value: v.trim() })),
    reason: reason.trim(),
  };
  return (
    <div
      className="mt-3 grid gap-3 sm:grid-cols-[1fr_140px] sm:items-end"
      data-testid={`candidate-offer-form-${c.id}`}
    >
      <SelectField
        label="Receiving window"
        value={win}
        onChange={(e) => setWin(e.target.value)}
        data-testid={`candidate-window-${c.id}`}
      >
        {c.capacity_windows.map((w) => (
          <option key={w.id} value={w.id}>
            {fmtDate(w.starts_at)} – {fmtDate(w.ends_at)} · {n(w.remaining_quantity)} {w.unit_code}{' '}
            free
          </option>
        ))}
      </SelectField>
      <TextField
        label={`Suggest for quantity (max ${n(c.max_offer_quantity)})`}
        inputMode="decimal"
        value={qty}
        onChange={(e) => {
          setQty(e.target.value);
          setPicked(suggest(pool, e.target.value));
          setConfirmed(false);
        }}
        data-testid={`candidate-qty-${c.id}`}
      />
      <ItemReservationPicker
        items={pool}
        qty={picked}
        onChange={(next) => {
          setPicked(next);
          setConfirmed(false);
        }}
        testPrefix={`candidate-${c.id}`}
      />
      <label className="flex items-center gap-2 text-sm sm:col-span-2">
        <input
          type="checkbox"
          checked={confirmed}
          onChange={(e) => setConfirmed(e.target.checked)}
          data-testid={`candidate-confirm-items-${c.id}`}
        />
        I confirm these exact items, totalling{' '}
        <b data-testid={`candidate-items-total-${c.id}`}>
          {total} {c.unit_code}
        </b>
        , are reserved for this offer.
      </label>
      <TextAreaField
        label="Reason for this match (recorded)"
        required
        rows={2}
        className="sm:col-span-2"
        value={reason}
        onChange={(e) => setReason(e.target.value)}
        data-testid={`candidate-reason-${c.id}`}
      />
      <div className="sm:col-span-2 space-y-2">
        <ErrorBanner err={act.err} title="Offer not authorized" />
        <Button
          loading={act.busy}
          disabled={!reason.trim() || !chosen.length || !confirmed}
          onClick={() =>
            void act.run('/admin/allocations', { body, idempotencyKey: key }, () =>
              navigate('/admin', { state: { notice: 'offered' } }),
            )
          }
          data-testid={`candidate-authorize-${c.id}`}
        >
          Authorize offer to {c.recipient_organization_name}
        </Button>
      </div>
    </div>
  );
}

export function AdminMatchingPage() {
  const { id } = useParams();
  const q = useApiQuery<{ donation: MatchableDonation; candidates: Candidate[] }>(
    `/admin/matching/donations/${id}/candidates`,
  );
  const [pick, setPick] = useState<string | null>(null);
  const d = q.data?.donation;
  return (
    <div data-testid="admin-matching-page">
      <PageHeader
        title={d ? `Match ${d.reference}` : 'Match donation'}
        crumbs={[{ label: 'Operations', to: '/admin' }, { label: 'Matching' }]}
        description="Open requests from verified NGOs in the same unit and a compatible food category (same category, or an explicitly configured pair)."
      />
      {q.loading && !q.data && <Skeleton rows={4} />}
      {q.error && <ErrorState error={q.error} onRetry={q.reload} />}
      {d && (
        <div className="space-y-5">
          <Card title="Donation" testId="matching-donation">
            <p className="text-sm">
              {d.food_description} · {d.donor_organization_name} · {d.pickup_city}
            </p>
            <p className="text-sm text-ink-soft">
              Total {qtyText(d.quantities)} · still unallocated {qtyText(d.remaining)} · pickup{' '}
              {fmtDate(d.available_from)} – {fmtDate(d.available_until)}
            </p>
            {d.legacy_unresolved_by_category.length > 0 && (
              <p className="mt-2 text-sm text-chili" data-testid="matching-legacy-hold">
                Historical offers without verified items still hold{' '}
                {d.legacy_unresolved_by_category
                  .map((x) => `${n(x.quantity)} ${x.unit_code} ${x.food_category_code}`)
                  .join(', ')}{' '}
                of this donation; that quantity cannot be reserved.
              </p>
            )}
          </Card>
          {q.data!.candidates.length === 0 && (
            <EmptyState title="No compatible NGO requests" testId="matching-empty">
              No open request in the same unit fits this donation yet.
            </EmptyState>
          )}
          {q.data!.candidates.map((c) => (
            <Card
              key={c.id}
              testId={`candidate-${c.id}`}
              title={`${c.recipient_organization_name} · ${c.recipient_city}`}
              actions={
                <Button
                  size="sm"
                  variant={pick === c.id ? 'secondary' : 'primary'}
                  onClick={() => setPick(pick === c.id ? null : c.id)}
                  data-testid={`candidate-select-${c.id}`}
                >
                  {pick === c.id ? 'Close' : 'Select'}
                </Button>
              }
            >
              <p className="flex flex-wrap items-center gap-2 text-sm">
                Needs {n(c.remaining_quantity)} {c.unit_code} ({c.food_category_code}) by{' '}
                {fmtDate(c.required_by)}
                {c.distance_km != null && (
                  <span className="text-ink-soft">· {c.distance_km} km away</span>
                )}
                {!c.same_category && (
                  <Badge tone="warning" label="Configured cross-category pair" />
                )}
              </p>
              {pick === c.id && <OfferForm c={c} donationId={d.id} items={d.items} />}
            </Card>
          ))}
          <Banner tone="info" title="Checks enforced by the server">
            Eligibility, remaining supply, remaining demand and receiving capacity are re-checked
            when you authorize; they cannot be overridden.
          </Banner>
        </div>
      )}
    </div>
  );
}

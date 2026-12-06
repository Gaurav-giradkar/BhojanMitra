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
import type { Candidate, MatchableDonation } from './types';

const n = (v: string) => Number(v).toString();

function OfferForm({ c, donationId }: { c: Candidate; donationId: string }) {
  const navigate = useNavigate();
  const [win, setWin] = useState(c.capacity_windows[0]?.id ?? '');
  const [qty, setQty] = useState(n(c.max_offer_quantity));
  const [reason, setReason] = useState('');
  const [key] = useState(newIdempotencyKey);
  const act = useAction();
  if (!c.capacity_windows.length)
    return (
      <p className="text-sm text-chili" data-testid={`candidate-no-window-${c.id}`}>
        No receiving-capacity window fits this pickup time and unit — cannot be offered.
      </p>
    );
  const body = {
    donation_id: donationId,
    request_id: c.id,
    capacity_window_id: win,
    quantity_value: qty.trim(),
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
        label={`Quantity (max ${n(c.max_offer_quantity)})`}
        inputMode="decimal"
        value={qty}
        onChange={(e) => setQty(e.target.value)}
        data-testid={`candidate-qty-${c.id}`}
      />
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
          disabled={!reason.trim() || !qty.trim()}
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
              {pick === c.id && <OfferForm c={c} donationId={d.id} />}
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

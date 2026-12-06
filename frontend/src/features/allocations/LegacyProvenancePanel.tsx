import { useState } from 'react';
import { Badge } from '../../components/ui/Badge';
import { Button } from '../../components/ui/Button';
import { TextAreaField } from '../../components/ui/Field';
import { Card, EmptyState, ErrorState, Skeleton } from '../../components/ui/Surface';
import { useApiQuery } from '../../lib/useApi';
import { ErrorBanner } from './actions';
import { fromMilli, ItemReservationPicker, toMilli } from './ItemReservationPicker';
import { ALLOC_LABEL, ALLOC_TONE, type LegacyAllocation } from './types';
import { useAction } from './useAction';

const PAGE = 20;
const n = (v: string | null) => (v == null ? '—' : Number(v).toString());

function ResolveForm({ a, onDone }: { a: LegacyAllocation; onDone: () => void }) {
  // The allocation's own hold is what is being resolved, so items are capped by verified reservations only.
  const pool = a.bucket_items.map((i) => ({ ...i, allocatable_quantity: i.available_quantity }));
  const [qty, setQty] = useState<Record<string, string>>({});
  const [reason, setReason] = useState('');
  const [confirmed, setConfirmed] = useState(false);
  const act = useAction();
  const chosen = Object.entries(qty).filter(([, v]) => v.trim() && Number(v) > 0);
  const total = fromMilli(chosen.reduce((s, [, v]) => s + toMilli(v), 0));
  const body = {
    items: chosen.map(([id, v]) => ({ donation_item_id: id, quantity_value: v.trim() })),
    reason: reason.trim(),
  };
  return (
    <div className="mt-3 grid gap-3 sm:grid-cols-2" data-testid={`legacy-resolve-form-${a.id}`}>
      <ItemReservationPicker
        items={pool}
        qty={qty}
        onChange={(next) => (setQty(next), setConfirmed(false))}
        testPrefix={`legacy-${a.id}`}
      />
      <TextAreaField
        label="Evidence / reason (recorded in the audit history)"
        value={reason}
        onChange={(e) => setReason(e.target.value)}
        className="sm:col-span-2"
        data-testid={`legacy-reason-${a.id}`}
      />
      <label className="flex items-center gap-2 text-sm sm:col-span-2">
        <input
          type="checkbox"
          checked={confirmed}
          onChange={(e) => setConfirmed(e.target.checked)}
          data-testid={`legacy-confirm-${a.id}`}
        />
        I confirm, from records, that these exact items totalling{' '}
        <b data-testid={`legacy-total-${a.id}`}>
          {total} of {n(a.quantity_value)} {a.unit_code}
        </b>{' '}
        were reserved by this allocation.
      </label>
      <ErrorBanner err={act.err} title="Provenance not resolved" />
      <Button
        size="sm"
        disabled={!confirmed || !reason.trim() || !chosen.length || act.busy}
        onClick={() =>
          void act.run(`/admin/allocations/${a.id}/resolve-provenance`, { body }, onDone)
        }
        data-testid={`legacy-submit-${a.id}`}
      >
        Record exact items
      </Button>
    </div>
  );
}

function LegacyRow({ a, onDone }: { a: LegacyAllocation; onDone: () => void }) {
  const [open, setOpen] = useState(false);
  return (
    <li className="px-5 py-3 text-sm" data-testid={`legacy-allocation-${a.id}`}>
      <div className="flex flex-wrap items-center gap-2">
        <p className="font-semibold">
          {a.donation.reference} → {a.recipient_organization_name} · {n(a.quantity_value)}{' '}
          {a.unit_code} {a.food_category_code}
        </p>
        <Badge tone={ALLOC_TONE[a.status]} label={ALLOC_LABEL[a.status]} />
        {a.task_status && <Badge tone="neutral" label={`Task ${a.task_status}`} />}
      </div>
      {a.receipt_lines.length > 0 && (
        <p className="text-ink-soft" data-testid={`legacy-receipts-${a.id}`}>
          Existing receipt:{' '}
          {a.receipt_lines
            .map(
              (r) =>
                `${r.food_description} presented ${n(r.presented_quantity)} / accepted ${n(r.accepted_quantity)} ${r.unit_code}`,
            )
            .join(' · ')}
        </p>
      )}
      <Button
        size="sm"
        variant="secondary"
        className="mt-2"
        onClick={() => setOpen((o) => !o)}
        data-testid={`legacy-open-${a.id}`}
      >
        {open ? 'Close' : 'Assign exact items'}
      </Button>
      {open && <ResolveForm a={a} onDone={onDone} />}
    </li>
  );
}

export function LegacyProvenancePanel() {
  const [page, setPage] = useState(1);
  const q = useApiQuery<LegacyAllocation[]>(
    `/admin/allocations/legacy-unresolved?page=${page}&page_size=${PAGE}`,
  );
  const total = Number(q.meta?.total ?? 0);
  return (
    <Card title="Unresolved historical allocations" testId="admin-legacy-provenance">
      {q.loading && !q.data && <Skeleton rows={2} />}
      {q.error && <ErrorState error={q.error} onRetry={q.reload} />}
      {q.data?.length === 0 && (
        <EmptyState title="Every allocation has verified item-level provenance" />
      )}
      {!!q.data?.length && (
        <ul className="-mx-5 -my-4 divide-y divide-line/70">
          {q.data.map((a) => (
            <LegacyRow key={a.id} a={a} onDone={q.reload} />
          ))}
        </ul>
      )}
      {total > PAGE && (
        <div className="mt-4 flex items-center gap-3 text-sm" data-testid="legacy-pagination">
          <Button
            size="sm"
            variant="secondary"
            disabled={page === 1}
            onClick={() => setPage(page - 1)}
            data-testid="legacy-prev"
          >
            Previous
          </Button>
          <span>
            Page {page} of {Math.ceil(total / PAGE)} · {total} unresolved
          </span>
          <Button
            size="sm"
            variant="secondary"
            disabled={page * PAGE >= total}
            onClick={() => setPage(page + 1)}
            data-testid="legacy-next"
          >
            Next
          </Button>
        </div>
      )}
    </Card>
  );
}

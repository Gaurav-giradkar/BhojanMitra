import { Link } from 'react-router-dom';
import { useState } from 'react';
import { Badge } from '../../components/ui/Badge';
import { Button } from '../../components/ui/Button';
import { SelectField, TextField } from '../../components/ui/Field';
import { PageHeader } from '../../components/ui/PageHeader';
import { Card, EmptyState, ErrorState, Skeleton } from '../../components/ui/Surface';
import { newIdempotencyKey, fieldErrors, useApiQuery } from '../../lib/useApi';
import { workspaceForOrgType } from '../../app/navigation';
import { fromLocalInput } from '../donations/donationForm';
import { fmtDate } from '../donations/labels';
import { ReservedItemsLine } from './ReservedItemsLine';
import type { FoodCategory, MeasurementUnit } from '../donations/types';
import { isOperational, useActiveOrg } from '../organizations/ActiveOrgContext';
import { SwitchContext } from '../system/WorkspacePendingPage';
import { ErrorBanner, ReasonDialog } from './actions';
import { useAction } from './useAction';
import { ConnectionsCard } from './ConnectionsCard';
import { NgoLogistics } from '../logistics/NgoLogistics';
import {
  ALLOC_LABEL,
  ALLOC_TONE,
  COORDINATION,
  type Allocation,
  type CapacityWindow,
  type NgoRequest,
} from './types';

const n = (v: string) => Number(v).toString();

function RequestForm({ orgId, onDone }: { orgId: string; onDone: () => void }) {
  const cats = useApiQuery<FoodCategory[]>('/reference/food-categories');
  const units = useApiQuery<MeasurementUnit[]>('/reference/measurement-units');
  const [f, setF] = useState({
    food_category_code: '',
    quantity_value: '',
    unit_code: '',
    required_by: '',
    notes: '',
  });
  const [key, setKey] = useState(newIdempotencyKey);
  const act = useAction();
  const fe = fieldErrors(act.err);
  const submit = () =>
    void act.run(
      '/ngo/requests',
      {
        body: { ...f, required_by: fromLocalInput(f.required_by), notes: f.notes.trim() || null },
        idempotencyKey: key,
        activeOrganizationId: orgId,
      },
      () => {
        setF({
          food_category_code: '',
          quantity_value: '',
          unit_code: '',
          required_by: '',
          notes: '',
        });
        setKey(newIdempotencyKey());
        onDone();
      },
    );
  return (
    <Card title="New food requirement" testId="ngo-request-form">
      <div className="grid gap-4 sm:grid-cols-2">
        <SelectField
          label="Food category"
          required
          value={f.food_category_code}
          error={fe.food_category_code}
          onChange={(e) => setF({ ...f, food_category_code: e.target.value })}
          data-testid="ngo-request-category-input"
        >
          <option value="">Choose…</option>
          {cats.data?.map((c) => (
            <option key={c.code} value={c.code}>
              {c.display_name}
            </option>
          ))}
        </SelectField>
        <TextField
          label="Required by"
          required
          type="datetime-local"
          value={f.required_by}
          error={fe.required_by}
          onChange={(e) => setF({ ...f, required_by: e.target.value })}
          data-testid="ngo-request-required-by-input"
        />
        <TextField
          label="Quantity"
          required
          inputMode="decimal"
          value={f.quantity_value}
          error={fe.quantity_value}
          onChange={(e) => setF({ ...f, quantity_value: e.target.value })}
          data-testid="ngo-request-quantity-input"
        />
        <SelectField
          label="Unit"
          required
          value={f.unit_code}
          error={fe.unit_code}
          onChange={(e) => setF({ ...f, unit_code: e.target.value })}
          data-testid="ngo-request-unit-input"
        >
          <option value="">Choose…</option>
          {units.data?.map((u) => (
            <option key={u.code} value={u.code}>
              {u.display_name}
            </option>
          ))}
        </SelectField>
        <TextField
          label="Notes"
          className="sm:col-span-2"
          maxLength={2000}
          value={f.notes}
          onChange={(e) => setF({ ...f, notes: e.target.value })}
          data-testid="ngo-request-notes-input"
        />
      </div>
      <div className="mt-4 space-y-3">
        <ErrorBanner err={act.err} title="Request not saved" />
        <Button
          loading={act.busy}
          disabled={!f.food_category_code || !f.quantity_value || !f.unit_code || !f.required_by}
          onClick={submit}
          data-testid="ngo-request-submit-button"
        >
          Submit requirement
        </Button>
      </div>
    </Card>
  );
}

function WindowForm({ orgId, onDone }: { orgId: string; onDone: () => void }) {
  const units = useApiQuery<MeasurementUnit[]>('/reference/measurement-units');
  const [f, setF] = useState({ starts_at: '', ends_at: '', max_quantity: '', unit_code: '' });
  const act = useAction();
  const fe = fieldErrors(act.err);
  const submit = () =>
    void act.run(
      '/ngo/capacity-windows',
      {
        body: { ...f, starts_at: fromLocalInput(f.starts_at), ends_at: fromLocalInput(f.ends_at) },
        activeOrganizationId: orgId,
      },
      () => {
        setF({ starts_at: '', ends_at: '', max_quantity: '', unit_code: '' });
        onDone();
      },
    );
  return (
    <Card title="Receiving capacity" testId="ngo-window-form">
      <div className="grid gap-4 sm:grid-cols-2">
        <TextField
          label="Can receive from"
          required
          type="datetime-local"
          value={f.starts_at}
          error={fe.starts_at}
          onChange={(e) => setF({ ...f, starts_at: e.target.value })}
          data-testid="ngo-window-starts-input"
        />
        <TextField
          label="Until"
          required
          type="datetime-local"
          value={f.ends_at}
          error={fe.ends_at}
          onChange={(e) => setF({ ...f, ends_at: e.target.value })}
          data-testid="ngo-window-ends-input"
        />
        <TextField
          label="Maximum quantity"
          required
          inputMode="decimal"
          value={f.max_quantity}
          error={fe.max_quantity}
          onChange={(e) => setF({ ...f, max_quantity: e.target.value })}
          data-testid="ngo-window-max-input"
        />
        <SelectField
          label="Unit"
          required
          value={f.unit_code}
          onChange={(e) => setF({ ...f, unit_code: e.target.value })}
          data-testid="ngo-window-unit-input"
        >
          <option value="">Choose…</option>
          {units.data?.map((u) => (
            <option key={u.code} value={u.code}>
              {u.display_name}
            </option>
          ))}
        </SelectField>
      </div>
      <div className="mt-4 space-y-3">
        <ErrorBanner err={act.err} title="Window not saved" />
        <Button
          variant="secondary"
          loading={act.busy}
          disabled={!f.starts_at || !f.ends_at || !f.max_quantity || !f.unit_code}
          onClick={submit}
          data-testid="ngo-window-submit-button"
        >
          Add window
        </Button>
      </div>
    </Card>
  );
}

function IncreaseButton({
  r,
  orgId,
  onDone,
}: {
  r: NgoRequest;
  orgId: string;
  onDone: () => void;
}) {
  const [open, setOpen] = useState(false);
  const [qty, setQty] = useState('');
  const act = useAction();
  return (
    <>
      <Button
        size="sm"
        variant="secondary"
        onClick={() => setOpen(true)}
        data-testid={`ngo-request-increase-${r.id}`}
      >
        Increase requirement
      </Button>
      <ReasonDialog
        open={open}
        title={`Increase ${r.food_category_code} · ${n(r.quantity_value)} ${r.unit_code}`}
        confirmLabel="Increase"
        onClose={() => setOpen(false)}
        busy={act.busy}
        err={act.err}
        testId="ngo-increase-dialog"
        onConfirm={(reason) =>
          void act.run(
            `/ngo/requests/${r.id}/increase`,
            { body: { additional_quantity: qty.trim(), reason }, activeOrganizationId: orgId },
            () => {
              setOpen(false);
              setQty('');
              onDone();
            },
          )
        }
      >
        <TextField
          label={`Additional quantity (${r.unit_code})`}
          required
          inputMode="decimal"
          value={qty}
          onChange={(e) => setQty(e.target.value)}
          data-testid="ngo-increase-qty-input"
        />
        <p className="text-xs text-ink-soft">
          Existing offers and accepted allocations stay unchanged. Requirements cannot be reduced.
        </p>
      </ReasonDialog>
    </>
  );
}

function OfferRow({ a, orgId, reload }: { a: Allocation; orgId: string; reload: () => void }) {
  const act = useAction();
  const [mode, setMode] = useState<'accept' | 'reject' | null>(null);
  const decide = (reason: string) =>
    void act.run(
      `/ngo/offers/${a.id}/${mode}`,
      { body: { reason: reason || null }, activeOrganizationId: orgId },
      () => {
        setMode(null);
        reload();
      },
    );
  return (
    <li
      className="flex flex-col gap-3 px-5 py-4 sm:flex-row sm:items-center"
      data-testid={`ngo-offer-${a.id}`}
    >
      <div className="min-w-0 flex-1 text-sm">
        <p className="font-semibold">
          {a.donation.reference} · {a.donation.food_description} · {n(a.quantity_value)}{' '}
          {a.unit_code}
        </p>
        <p className="text-ink-soft">
          From {a.donor_organization_name} ({a.donation.pickup_city}) · {a.food_category_code} ·
          pickup {fmtDate(a.donation.available_from)} – {fmtDate(a.donation.available_until)}
          {a.status === 'OFFERED' && a.expires_at && ` · respond by ${fmtDate(a.expires_at)}`}
        </p>
        {a.decision_reason && <p>Reason: {a.decision_reason}</p>}
        <ReservedItemsLine a={a} />
      </div>
      <Badge
        tone={ALLOC_TONE[a.status]}
        label={ALLOC_LABEL[a.status]}
        code={a.status}
        testId={`ngo-offer-status-${a.id}`}
      />
      {a.status === 'OFFERED' && a.provenance_status === 'VERIFIED' && (
        <div className="flex gap-2">
          <Button
            size="sm"
            variant="success"
            onClick={() => setMode('accept')}
            data-testid={`ngo-offer-accept-${a.id}`}
          >
            Accept
          </Button>
          <Button
            size="sm"
            variant="secondary"
            onClick={() => setMode('reject')}
            data-testid={`ngo-offer-reject-${a.id}`}
          >
            Reject
          </Button>
        </div>
      )}
      {a.connection_id && (
        <Link
          className="text-sm font-semibold underline"
          to={`/connections/${a.connection_id}`}
          data-testid={`ngo-offer-connection-${a.id}`}
        >
          Contacts · {COORDINATION[a.coordination_status!]}
        </Link>
      )}
      <ReasonDialog
        open={!!mode}
        title={mode === 'accept' ? 'Accept this offer?' : 'Reject this offer?'}
        required={mode === 'reject'}
        confirmLabel={mode === 'accept' ? 'Accept offer' : 'Reject offer'}
        onClose={() => setMode(null)}
        onConfirm={decide}
        busy={act.busy}
        err={act.err}
        testId="ngo-offer-dialog"
      >
        {mode === 'accept' && (
          <p className="text-sm text-ink-soft">
            Accepting shares your contact details with the donor and theirs with you.
          </p>
        )}
      </ReasonDialog>
    </li>
  );
}

function List<T>({
  title,
  q,
  render,
  empty,
  testId,
}: {
  title: string;
  q: {
    data: T[] | null;
    loading: boolean;
    error: import('../../lib/apiClient').ApiError | null;
    reload: () => void;
  };
  render: (x: T) => React.ReactNode;
  empty: string;
  testId: string;
}) {
  return (
    <Card title={title} testId={testId}>
      {q.loading && !q.data && <Skeleton rows={2} />}
      {q.error && <ErrorState error={q.error} onRetry={q.reload} />}
      {q.data?.length === 0 && <EmptyState title={empty} />}
      {!!q.data?.length && (
        <ul className="-mx-5 -my-4 divide-y divide-line/70">{q.data.map(render)}</ul>
      )}
    </Card>
  );
}

function Workspace({ orgId, name }: { orgId: string; name: string }) {
  const reqs = useApiQuery<NgoRequest[]>('/ngo/requests', orgId);
  const wins = useApiQuery<CapacityWindow[]>('/ngo/capacity-windows', orgId);
  const offers = useApiQuery<Allocation[]>('/ngo/offers', orgId);
  return (
    <div className="space-y-6" data-testid="ngo-workspace">
      <PageHeader
        title="NGO workspace"
        description={`Acting as ${name}. Offers come from administrators after eligibility and capacity checks.`}
      />
      <ConnectionsCard orgId={orgId} />
      <NgoLogistics orgId={orgId} />
      <List
        title="Incoming offers"
        q={offers}
        empty="No offers yet"
        testId="ngo-offers"
        render={(a) => (
          <OfferRow
            key={a.id}
            a={a}
            orgId={orgId}
            reload={() => (offers.reload(), reqs.reload(), wins.reload())}
          />
        )}
      />
      <div className="grid gap-6 lg:grid-cols-2">
        <RequestForm orgId={orgId} onDone={reqs.reload} />
        <WindowForm orgId={orgId} onDone={wins.reload} />
      </div>
      <List
        title="Your requirements"
        q={reqs}
        empty="No requirements submitted"
        testId="ngo-requests"
        render={(r) => (
          <li
            key={r.id}
            className="flex items-center gap-3 px-5 py-3 text-sm"
            data-testid={`ngo-request-${r.id}`}
          >
            <div className="flex-1">
              <p className="font-semibold">
                {r.food_category_code} · {n(r.quantity_value)} {r.unit_code} by{' '}
                {fmtDate(r.required_by)}
              </p>
              <p className="text-ink-soft">
                Accepted {n(r.accepted_quantity)} · still open {n(r.remaining_quantity)}
              </p>
              {Number(r.received_shortfall_quantity) > 0 && (
                <p className="text-chili" data-testid={`ngo-request-shortfall-${r.id}`}>
                  Receipt shortfall {n(r.received_shortfall_quantity)} {r.unit_code}:{' '}
                  {r.status_reason}
                </p>
              )}
            </div>
            {r.status === 'OPEN' && <IncreaseButton r={r} orgId={orgId} onDone={reqs.reload} />}
            <Badge
              tone={
                r.status === 'OPEN' ? 'pending' : r.status === 'FULFILLED' ? 'success' : 'neutral'
              }
              label={r.status}
              testId={`ngo-request-status-${r.id}`}
            />
          </li>
        )}
      />
      <List
        title="Capacity windows"
        q={wins}
        empty="No capacity windows"
        testId="ngo-windows"
        render={(w) => (
          <li
            key={w.id}
            className="flex items-center gap-3 px-5 py-3 text-sm"
            data-testid={`ngo-window-${w.id}`}
          >
            <p className="flex-1">
              {fmtDate(w.starts_at)} – {fmtDate(w.ends_at)} · up to {n(w.max_quantity)}{' '}
              {w.unit_code} · {n(w.remaining_quantity)} free
            </p>
            <Badge tone={w.status === 'ACTIVE' ? 'success' : 'neutral'} label={w.status} />
          </li>
        )}
      />
    </div>
  );
}

export function NgoWorkspacePage() {
  const { active } = useActiveOrg();
  if (!active || active.organization_type !== 'RECIPIENT' || !isOperational(active))
    return (
      <div className="mx-auto max-w-3xl">
        <SwitchContext workspace={workspaceForOrgType('RECIPIENT')} />
      </div>
    );
  return (
    <Workspace
      key={active.organization_id}
      orgId={active.organization_id}
      name={active.organization_display_name}
    />
  );
}

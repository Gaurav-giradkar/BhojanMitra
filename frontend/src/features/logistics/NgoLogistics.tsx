import { useState } from 'react';
import { Badge } from '../../components/ui/Badge';
import { Button } from '../../components/ui/Button';
import { SelectField, TextField } from '../../components/ui/Field';
import { Banner, Card, EmptyState } from '../../components/ui/Surface';
import { apiRequest } from '../../lib/apiClient';
import { useApiQuery } from '../../lib/useApi';
import { ErrorBanner, ReasonDialog } from '../allocations/actions';
import { toErr, useAction } from '../allocations/useAction';
import { fmtDate, humanize } from '../donations/labels';
import { IncidentForm } from './IncidentForm';
import type { DistributionRec, Lot, Task } from './types';
import { TaskTimeline, UnresolvedNotice } from './VolunteerPage';

const n = (v: string | null) => (v == null ? '—' : Number(v).toString());

function OtpButton({ t, orgId }: { t: Task; orgId: string }) {
  const [otp, setOtp] = useState<{ code: string; expires_at: string } | null>(null);
  const act = useAction();
  const issue = async () => {
    act.setErr(null);
    try {
      setOtp(
        (
          await apiRequest<{ code: string; expires_at: string }>(`/ngo/tasks/${t.id}/otp`, {
            method: 'POST',
            activeOrganizationId: orgId,
          })
        ).data,
      );
    } catch (x) {
      act.setErr(toErr(x));
    }
  };
  return (
    <div className="mt-2 space-y-2">
      <Button
        size="sm"
        variant="secondary"
        onClick={() => void issue()}
        data-testid={`ngo-otp-issue-${t.id}`}
      >
        {otp ? 'Issue a new code' : 'Show handover code'}
      </Button>
      {otp && (
        <p
          className="font-mono text-2xl font-bold tracking-[0.3em]"
          data-testid={`ngo-otp-code-${t.id}`}
        >
          {otp.code}{' '}
          <span className="font-sans text-xs font-normal tracking-normal text-ink-soft">
            valid until {fmtDate(otp.expires_at)} · tell it only to the volunteer in person
          </span>
        </p>
      )}
      <ErrorBanner err={act.err} />
    </div>
  );
}

function ReceiptForm({ t, orgId, onDone }: { t: Task; orgId: string; onDone: () => void }) {
  const presented = t.items.filter((i) => i.receipt);
  const [rows, setRows] = useState(
    Object.fromEntries(
      presented.map((i) => [
        i.donation_item_id,
        {
          accepted: n(i.receipt?.presented_quantity ?? '0'),
          rejected: '0',
          unaccounted: '0',
          reason: '',
        },
      ]),
    ),
  );
  const act = useAction();
  const items = presented.map((i) => {
    const r = rows[i.donation_item_id]!;
    return {
      donation_item_id: i.donation_item_id,
      accepted_quantity: r.accepted || '0',
      rejected_quantity: r.rejected || '0',
      unaccounted_quantity: r.unaccounted || '0',
      discrepancy_reason: r.reason || null,
    };
  });
  return (
    <div
      className="mt-3 space-y-3 rounded-lg border border-line p-3"
      data-testid={`receipt-form-${t.id}`}
    >
      <p className="text-sm font-semibold">
        Confirm what you received. Accepted + rejected + unaccounted must equal the presented
        quantity. Only accepted food enters inventory.
      </p>
      {presented.map((i) => {
        const r = rows[i.donation_item_id]!;
        const up = (k: string) => (e: { target: { value: string } }) =>
          setRows({ ...rows, [i.donation_item_id]: { ...r, [k]: e.target.value } });
        return (
          <div key={i.donation_item_id} className="grid gap-2 sm:grid-cols-4">
            <p className="text-sm sm:col-span-4">
              {i.food_description}: presented {n(i.receipt?.presented_quantity ?? null)}{' '}
              {i.unit_code}
            </p>
            <TextField
              label="Accepted"
              value={r.accepted}
              onChange={up('accepted')}
              data-testid={`receipt-accepted-${i.donation_item_id}`}
            />
            <TextField
              label="Rejected"
              value={r.rejected}
              onChange={up('rejected')}
              data-testid={`receipt-rejected-${i.donation_item_id}`}
            />
            <TextField
              label="Unaccounted"
              value={r.unaccounted}
              onChange={up('unaccounted')}
              data-testid={`receipt-unaccounted-${i.donation_item_id}`}
            />
            <TextField
              label="Discrepancy reason"
              value={r.reason}
              onChange={up('reason')}
              data-testid={`receipt-reason-${i.donation_item_id}`}
            />
          </div>
        );
      })}
      <ErrorBanner err={act.err} title="Receipt not recorded" />
      <Button
        loading={act.busy}
        onClick={() =>
          void act.run(
            `/ngo/tasks/${t.id}/receipt`,
            { body: { items }, activeOrganizationId: orgId },
            onDone,
          )
        }
        data-testid={`receipt-confirm-${t.id}`}
      >
        Confirm receipt
      </Button>
    </div>
  );
}

function Deliveries({
  orgId,
  tasks,
  reload,
}: {
  orgId: string;
  tasks: Task[];
  reload: () => void;
}) {
  const mine = tasks;
  return (
    <Card title="Deliveries" testId="ngo-deliveries">
      {mine.length === 0 ? (
        <EmptyState title="No deliveries yet" />
      ) : (
        mine.map((t) => (
          <div
            key={t.id}
            className="border-b border-line/60 py-3 last:border-0"
            data-testid={`ngo-task-${t.id}`}
          >
            <p className="flex flex-wrap items-center gap-2 text-sm font-semibold">
              {t.donation_reference} · {n(t.quantity_value)} {t.unit_code} from{' '}
              {t.donor.display_name}
              <Badge
                tone={t.status === 'RECEIVED' ? 'success' : 'pending'}
                label={humanize(t.status)}
                testId={`ngo-task-status-${t.id}`}
              />
            </p>
            <p className="text-xs text-ink-soft">
              Volunteer: {t.volunteer?.display_name ?? 'not assigned yet'}
            </p>
            <p className="text-xs text-ink-soft" data-testid={`ngo-task-items-${t.id}`}>
              Reserved:{' '}
              {t.items
                .map((i) => `${i.food_description} ${n(i.reserved_quantity)} ${i.unit_code}`)
                .join(' · ') || '—'}
            </p>
            <UnresolvedNotice t={t} />
            {t.provenance_status === 'VERIFIED' &&
              ['ACCEPTED', 'PICKED_UP', 'IN_TRANSIT', 'DELIVERED'].includes(t.status) && (
                <OtpButton t={t} orgId={orgId} />
              )}
            {t.provenance_status === 'VERIFIED' && t.status === 'HANDOVER_VERIFIED' && (
              <ReceiptForm t={t} orgId={orgId} onDone={reload} />
            )}
            <TaskTimeline t={t} />
          </div>
        ))
      )}
    </Card>
  );
}

function Inventory({ orgId, lots, reload }: { orgId: string; lots: Lot[]; reload: () => void }) {
  const act = useAction();
  const [dispose, setDispose] = useState<Lot | null>(null);
  const [qty, setQty] = useState('');
  return (
    <Card title="Inventory" testId="ngo-inventory">
      {lots.length === 0 ? (
        <EmptyState title="No inventory yet" />
      ) : (
        <ul className="divide-y divide-line/60 text-sm">
          {lots.map((l) => (
            <li
              key={l.id}
              className="flex flex-wrap items-center gap-3 py-2"
              data-testid={`lot-${l.id}`}
            >
              <span className="flex-1">
                <b>{l.food_description}</b> · {l.food_category_code} · received{' '}
                {n(l.received_quantity)} · distributed {n(l.distributed_quantity)} ·{' '}
                <b>
                  available {n(l.available)} {l.unit_code}
                </b>
                {Number(l.reserved) > 0 && ` (${n(l.reserved)} reserved)`} · use by{' '}
                {fmtDate(l.expires_at)}
              </span>
              {(l.status === 'QUARANTINED' || l.expired) && (
                <Badge
                  tone="danger"
                  label={l.status === 'QUARANTINED' ? 'Quarantined' : 'Expired'}
                />
              )}
              {Number(l.available) > 0 && (
                <Button
                  size="sm"
                  variant="ghost"
                  onClick={() => setDispose(l)}
                  data-testid={`lot-dispose-${l.id}`}
                >
                  Dispose
                </Button>
              )}
            </li>
          ))}
        </ul>
      )}
      <ReasonDialog
        open={!!dispose}
        title={`Dispose ${dispose?.food_description ?? ''}`}
        confirmLabel="Record disposal"
        onClose={() => setDispose(null)}
        busy={act.busy}
        err={act.err}
        testId="lot-dispose-dialog"
        onConfirm={(reason) =>
          void act.run(
            `/ngo/inventory/${dispose!.id}/dispose`,
            { body: { quantity: qty, reason }, activeOrganizationId: orgId },
            () => {
              setDispose(null);
              setQty('');
              reload();
            },
          )
        }
      >
        <TextField
          label={`Quantity (${dispose?.unit_code ?? ''})`}
          value={qty}
          onChange={(e) => setQty(e.target.value)}
          data-testid="lot-dispose-qty"
        />
        <p className="text-xs text-ink-soft">
          Disposal reduces stock but never counts as fulfilled demand.
        </p>
      </ReasonDialog>
    </Card>
  );
}

function Distributions({
  orgId,
  lots,
  reload,
}: {
  orgId: string;
  lots: Lot[];
  reload: () => void;
}) {
  const list = useApiQuery<DistributionRec[]>('/ngo/distributions', orgId);
  const usable = lots.filter((l) => l.distributable && Number(l.available) > 0);
  const [f, setF] = useState({ title: '', beneficiary_count: '', lot_id: '', quantity: '' });
  const act = useAction();
  const refresh = () => {
    list.reload();
    reload();
  };
  return (
    <Card title="Distribution" testId="ngo-distributions">
      <div className="grid gap-3 sm:grid-cols-4">
        <TextField
          label="Event / title"
          value={f.title}
          onChange={(e) => setF({ ...f, title: e.target.value })}
          data-testid="dist-title-input"
        />
        <TextField
          label="Beneficiaries"
          inputMode="numeric"
          value={f.beneficiary_count}
          onChange={(e) => setF({ ...f, beneficiary_count: e.target.value })}
          data-testid="dist-beneficiaries-input"
        />
        <SelectField
          label="Inventory lot"
          value={f.lot_id}
          onChange={(e) => setF({ ...f, lot_id: e.target.value })}
          data-testid="dist-lot-input"
        >
          <option value="">Choose…</option>
          {usable.map((l) => (
            <option key={l.id} value={l.id}>
              {l.food_description} · {n(l.available)} {l.unit_code}
            </option>
          ))}
        </SelectField>
        <TextField
          label="Quantity"
          value={f.quantity}
          onChange={(e) => setF({ ...f, quantity: e.target.value })}
          data-testid="dist-qty-input"
        />
      </div>
      <div className="mt-3 space-y-2">
        <ErrorBanner err={act.err} />
        <Button
          loading={act.busy}
          disabled={!f.title || !f.lot_id || !f.quantity}
          onClick={() =>
            void act.run(
              '/ngo/distributions',
              {
                body: {
                  title: f.title,
                  beneficiary_count: Number(f.beneficiary_count || 0),
                  items: [{ lot_id: f.lot_id, quantity: f.quantity }],
                },
                activeOrganizationId: orgId,
              },
              () => {
                setF({ title: '', beneficiary_count: '', lot_id: '', quantity: '' });
                refresh();
              },
            )
          }
          data-testid="dist-create-button"
        >
          Reserve for distribution
        </Button>
        <p className="text-xs text-ink-soft">
          Stock is deducted only when you confirm the distribution happened. Cancelling releases the
          reservation.
        </p>
      </div>
      <ul className="mt-4 divide-y divide-line/60 text-sm">
        {list.data?.map((d) => (
          <li
            key={d.id}
            className="flex flex-wrap items-center gap-2 py-2"
            data-testid={`dist-${d.id}`}
          >
            <span className="flex-1">
              <b>{d.title}</b> · {d.beneficiary_count} beneficiaries ·{' '}
              {d.items
                .map((i) => `${i.food_description} ${n(i.quantity)} ${i.unit_code}`)
                .join(', ')}{' '}
              · {fmtDate(d.created_at)}
            </span>
            <Badge
              tone={
                d.status === 'CONFIRMED'
                  ? 'success'
                  : d.status === 'RESERVED'
                    ? 'pending'
                    : 'neutral'
              }
              label={humanize(d.status)}
            />
            {d.status === 'RESERVED' && d.items.some((i) => i.blocked_reason) && (
              <Badge
                tone="danger"
                label={`Blocked: ${d.items
                  .filter((i) => i.blocked_reason)
                  .map((i) => `${i.food_description} ${i.blocked_reason}`)
                  .join(', ')}`}
                testId={`dist-blocked-${d.id}`}
              />
            )}
            {d.status === 'RESERVED' && (
              <>
                <Button
                  size="sm"
                  disabled={d.items.some((i) => i.blocked_reason)}
                  onClick={() =>
                    void act.run(
                      `/ngo/distributions/${d.id}/confirm`,
                      { activeOrganizationId: orgId },
                      refresh,
                    )
                  }
                  data-testid={`dist-confirm-${d.id}`}
                >
                  Confirm distributed
                </Button>
                <Button
                  size="sm"
                  variant="ghost"
                  onClick={() =>
                    void act.run(
                      `/ngo/distributions/${d.id}/cancel`,
                      { body: { reason: 'Cancelled by NGO' }, activeOrganizationId: orgId },
                      refresh,
                    )
                  }
                  data-testid={`dist-cancel-${d.id}`}
                >
                  Cancel
                </Button>
              </>
            )}
          </li>
        ))}
      </ul>
    </Card>
  );
}

export function NgoLogistics({ orgId }: { orgId: string }) {
  const tasks = useApiQuery<Task[]>('/ngo/tasks', orgId);
  const lots = useApiQuery<Lot[]>('/ngo/inventory', orgId);
  return (
    <div className="space-y-6" data-testid="ngo-logistics">
      {tasks.error && <Banner tone="danger" title={tasks.error.message} />}
      <Deliveries
        orgId={orgId}
        tasks={tasks.data ?? []}
        reload={() => (tasks.reload(), lots.reload())}
      />
      <Inventory orgId={orgId} lots={lots.data ?? []} reload={lots.reload} />
      <Distributions orgId={orgId} lots={lots.data ?? []} reload={lots.reload} />
      <IncidentForm
        orgId={orgId}
        lots={(lots.data ?? []).map((l) => ({
          id: l.id,
          label: `${l.food_description} (${l.unit_code})`,
        }))}
        tasks={(tasks.data ?? []).map((t) => ({ id: t.id, label: t.donation_reference }))}
      />
    </div>
  );
}

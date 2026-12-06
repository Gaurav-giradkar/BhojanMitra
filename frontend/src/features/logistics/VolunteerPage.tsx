import { useState } from 'react';
import { Badge } from '../../components/ui/Badge';
import { Button } from '../../components/ui/Button';
import { SelectField, TextField } from '../../components/ui/Field';
import { PageHeader } from '../../components/ui/PageHeader';
import { Banner, Card, EmptyState, ErrorState, Skeleton } from '../../components/ui/Surface';
import { useApiQuery } from '../../lib/useApi';
import { ErrorBanner, ReasonDialog } from '../allocations/actions';
import { useAction } from '../allocations/useAction';
import { fmtDate, humanize } from '../donations/labels';
import { isDemoSession } from '../landing/LandingPage';
import { apiRequest } from '../../lib/apiClient';
import { IncidentForm } from './IncidentForm';
import type { Task, VolunteerProfile } from './types';

const NEXT: Record<string, 'PICKED_UP' | 'IN_TRANSIT' | 'DELIVERED' | undefined> = {
  ACCEPTED: 'PICKED_UP',
  PICKED_UP: 'IN_TRANSIT',
  IN_TRANSIT: 'DELIVERED',
};
const n = (v: string) => Number(v).toString();

export function UnresolvedNotice({ t }: { t: Task }) {
  if (t.provenance_status !== 'LEGACY_UNRESOLVED') return null;
  return (
    <Banner
      tone="danger"
      title="Item provenance unresolved"
      testId={`task-provenance-unresolved-${t.id}`}
    >
      This historical task has no verified item-level reservation, so pickup, handover and receipt
      are blocked until an administrator resolves it.
    </Banner>
  );
}

export function TaskTimeline({ t }: { t: Task }) {
  return (
    <ol
      className="mt-2 space-y-1 border-l-2 border-line pl-3 text-xs text-ink-soft"
      data-testid={`task-timeline-${t.id}`}
    >
      {t.timeline.map((e, i) => (
        <li key={i}>
          {fmtDate(e.created_at)} · {humanize(e.event_type)} · {humanize(e.actor_type)}
          {e.note ? ` — ${e.note}` : ''}
        </li>
      ))}
    </ol>
  );
}

function ProfileForm({ p, onDone }: { p: VolunteerProfile | null; onDone: () => void }) {
  const [f, setF] = useState({
    service_area: p?.service_area ?? '',
    vehicle_type: p?.vehicle_type ?? 'TWO_WHEELER',
    vehicle_capacity: p?.vehicle_capacity ?? '',
    availability_status: p?.availability_status === 'AVAILABLE' ? 'AVAILABLE' : 'UNAVAILABLE',
    availability_notes: p?.availability_notes ?? '',
    emergency_contact: p?.emergency_contact ?? '',
  });
  const act = useAction();
  const set = (k: keyof typeof f) => (e: { target: { value: string } }) =>
    setF({ ...f, [k]: e.target.value });
  return (
    <Card title="Volunteer profile" testId="volunteer-profile-form">
      {p && (
        <p className="mb-3 text-sm">
          Verification:{' '}
          <Badge
            tone={p.verification_status === 'ACTIVE' ? 'success' : 'pending'}
            label={p.verification_status}
            testId="volunteer-verification-status"
          />
        </p>
      )}
      <div className="grid gap-4 sm:grid-cols-2">
        <TextField
          label="Service area"
          required
          value={f.service_area}
          onChange={set('service_area')}
          data-testid="volunteer-area-input"
        />
        <SelectField
          label="Transport"
          value={f.vehicle_type}
          onChange={set('vehicle_type')}
          data-testid="volunteer-vehicle-input"
        >
          {['WALK', 'BICYCLE', 'TWO_WHEELER', 'CAR', 'VAN', 'OTHER'].map((v) => (
            <option key={v} value={v}>
              {humanize(v)}
            </option>
          ))}
        </SelectField>
        <TextField
          label="Carrying capacity"
          placeholder="e.g. 2 large crates"
          value={f.vehicle_capacity}
          onChange={set('vehicle_capacity')}
          data-testid="volunteer-capacity-input"
        />
        <SelectField
          label="Availability"
          value={f.availability_status}
          onChange={set('availability_status')}
          data-testid="volunteer-availability-input"
        >
          <option value="AVAILABLE">Available</option>
          <option value="UNAVAILABLE">Unavailable</option>
        </SelectField>
        <TextField
          label="Availability notes"
          placeholder="e.g. weekdays after 6pm"
          value={f.availability_notes}
          onChange={set('availability_notes')}
          data-testid="volunteer-availability-notes-input"
        />
        <TextField
          label="Emergency contact"
          value={f.emergency_contact}
          onChange={set('emergency_contact')}
          data-testid="volunteer-emergency-input"
        />
      </div>
      <div className="mt-4 space-y-2">
        <ErrorBanner err={act.err} title="Profile not saved" />
        <Button
          loading={act.busy}
          disabled={!f.service_area.trim()}
          onClick={() =>
            void act.run(
              '/volunteer/profile',
              {
                method: 'PUT',
                body: {
                  ...f,
                  vehicle_capacity: f.vehicle_capacity || null,
                  availability_notes: f.availability_notes || null,
                  emergency_contact: f.emergency_contact || null,
                },
              },
              onDone,
            )
          }
          data-testid="volunteer-profile-save"
        >
          Save profile
        </Button>
      </div>
    </Card>
  );
}

function OtpForm({ t, onDone }: { t: Task; onDone: () => void }) {
  const [code, setCode] = useState('');
  const [qty, setQty] = useState<Record<string, string>>(
    Object.fromEntries(t.items.map((i) => [i.donation_item_id, n(i.quantity_value)])),
  );
  const act = useAction();
  const items = t.items
    .filter((i) => (qty[i.donation_item_id] ?? '').trim() && Number(qty[i.donation_item_id]) !== 0)
    .map((i) => ({
      donation_item_id: i.donation_item_id,
      presented_quantity: qty[i.donation_item_id]!.trim(),
    }));
  return (
    <div
      className="mt-3 space-y-3 rounded-lg border border-line p-3"
      data-testid={`otp-form-${t.id}`}
    >
      <p className="text-sm font-semibold">
        Handover: enter the 6-digit code shown to the NGO, and the quantity you are handing over for
        each reserved item (leave blank if none).
      </p>
      {t.items.map((i) => (
        <TextField
          key={i.donation_item_id}
          label={`${i.food_description} (reserved ${n(i.reserved_quantity)} ${i.unit_code})`}
          inputMode="decimal"
          value={qty[i.donation_item_id]}
          onChange={(e) => setQty({ ...qty, [i.donation_item_id]: e.target.value })}
          data-testid={`otp-presented-${i.donation_item_id}`}
        />
      ))}
      <TextField
        label="Handover code"
        inputMode="numeric"
        maxLength={6}
        value={code}
        onChange={(e) => setCode(e.target.value.replace(/\D/g, ''))}
        data-testid="otp-code-input"
      />
      {isDemoSession() && (
        <Button
          size="sm"
          variant="secondary"
          onClick={() =>
            void apiRequest<{ code: string }>(`/demo/volunteer/tasks/${t.id}/handover-code`, {
              method: 'POST',
            })
              .then((r) => setCode(r.data.code))
              .catch(() => setCode(''))
          }
          data-testid="demo-show-ngo-code"
        >
          Demo: show the fictional NGO&apos;s code
        </Button>
      )}
      <ErrorBanner err={act.err} title="Handover not verified" />
      <Button
        loading={act.busy}
        disabled={code.length !== 6 || items.length === 0}
        onClick={() =>
          void act.run(`/volunteer/tasks/${t.id}/verify-otp`, { body: { code, items } }, onDone)
        }
        data-testid="otp-verify-button"
      >
        Verify handover
      </Button>
    </div>
  );
}

function TaskCard({ t, reload }: { t: Task; reload: () => void }) {
  const act = useAction();
  const [decline, setDecline] = useState(false);
  const next = NEXT[t.status];
  return (
    <Card
      title={`${t.donation_reference} · ${n(t.quantity_value)} ${t.unit_code} ${t.food_category_code}`}
      testId={`volunteer-task-${t.id}`}
      actions={
        <Badge
          tone={t.status === 'RECEIVED' ? 'success' : 'pending'}
          label={humanize(t.status)}
          testId={`volunteer-task-status-${t.id}`}
        />
      }
    >
      <div className="space-y-1 text-sm">
        <p>
          <b>Pickup:</b> {t.donor.display_name} · {t.pickup_address} · {t.donor.phone ?? '—'}
        </p>
        <p>
          <b>Window:</b> {fmtDate(t.available_from)} – {fmtDate(t.available_until)}
        </p>
        {t.pickup_notes && (
          <p>
            <b>Instructions:</b> {t.pickup_notes}
          </p>
        )}
        <p>
          <b>Deliver to:</b> {t.recipient.display_name} · {t.recipient.address} ·{' '}
          {t.recipient.phone ?? '—'}
        </p>
        <p className="text-ink-soft" data-testid={`task-reserved-items-${t.id}`}>
          {t.items
            .map((i) => `${i.food_description} ${n(i.reserved_quantity)} ${i.unit_code}`)
            .join(' · ')}
        </p>
      </div>
      <UnresolvedNotice t={t} />
      <div className="mt-3 flex flex-wrap gap-2">
        {t.status === 'ASSIGNED' && (
          <>
            <Button
              size="sm"
              variant="success"
              loading={act.busy}
              onClick={() =>
                void act.run(`/volunteer/tasks/${t.id}/respond`, { body: { accept: true } }, reload)
              }
              data-testid={`task-accept-${t.id}`}
            >
              Accept task
            </Button>
            <Button
              size="sm"
              variant="secondary"
              onClick={() => setDecline(true)}
              data-testid={`task-decline-${t.id}`}
            >
              Decline
            </Button>
          </>
        )}
        {next && t.provenance_status === 'VERIFIED' && (
          <Button
            size="sm"
            loading={act.busy}
            onClick={() =>
              void act.run(`/volunteer/tasks/${t.id}/progress`, { body: { status: next } }, reload)
            }
            data-testid={`task-progress-${t.id}`}
          >
            Mark {humanize(next).toLowerCase()}
          </Button>
        )}
      </div>
      <div className="mt-2">
        <ErrorBanner err={act.err} />
      </div>
      {t.status === 'DELIVERED' && t.provenance_status === 'VERIFIED' && (
        <OtpForm t={t} onDone={reload} />
      )}
      <TaskTimeline t={t} />
      <ReasonDialog
        open={decline}
        title="Decline this task?"
        confirmLabel="Decline"
        onClose={() => setDecline(false)}
        busy={act.busy}
        err={act.err}
        testId="task-decline-dialog"
        onConfirm={(reason) =>
          void act.run(
            `/volunteer/tasks/${t.id}/respond`,
            { body: { accept: false, reason } },
            () => {
              setDecline(false);
              reload();
            },
          )
        }
      />
    </Card>
  );
}

export function VolunteerPage() {
  const prof = useApiQuery<VolunteerProfile | null>('/volunteer/profile');
  const active = prof.data?.verification_status === 'ACTIVE';
  const tasks = useApiQuery<Task[]>(active ? '/volunteer/tasks' : null);
  const open =
    tasks.data?.filter((t) => !['RECEIVED', 'CANCELLED', 'HANDOVER_VERIFIED'].includes(t.status)) ??
    [];
  const done =
    tasks.data?.filter((t) => ['RECEIVED', 'HANDOVER_VERIFIED'].includes(t.status)) ?? [];
  return (
    <div className="mx-auto max-w-5xl space-y-6" data-testid="volunteer-page">
      <PageHeader
        title="Volunteer"
        description="Pickups assigned by administrators. Progress is updated manually; there is no live GPS tracking."
      />
      {prof.loading && <Skeleton rows={3} />}
      {prof.error && <ErrorState error={prof.error} onRetry={prof.reload} />}
      {!prof.loading && !prof.error && <ProfileForm p={prof.data ?? null} onDone={prof.reload} />}
      {prof.data && !active && (
        <Banner tone="info" title="Waiting for verification">
          An administrator must verify your profile before tasks can be assigned.
        </Banner>
      )}
      {active && (
        <>
          <h2 className="font-display text-xl font-semibold">Active tasks</h2>
          {tasks.loading && <Skeleton rows={2} />}
          {open.length === 0 && !tasks.loading && <EmptyState title="No active tasks" />}
          {open.map((t) => (
            <TaskCard key={t.id} t={t} reload={tasks.reload} />
          ))}
          <h2 className="font-display text-xl font-semibold">Completed</h2>
          {done.length === 0 && <p className="text-sm text-ink-soft">None yet.</p>}
          {done.map((t) => (
            <Card key={t.id} title={`${t.donation_reference} · ${humanize(t.status)}`}>
              <TaskTimeline t={t} />
            </Card>
          ))}
          <IncidentForm />
        </>
      )}
    </div>
  );
}

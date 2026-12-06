import { useState } from 'react';
import { Badge } from '../../components/ui/Badge';
import { Button } from '../../components/ui/Button';
import { SelectField } from '../../components/ui/Field';
import { Card, EmptyState } from '../../components/ui/Surface';
import { useApiQuery } from '../../lib/useApi';
import { ErrorBanner, ReasonDialog } from '../allocations/actions';
import { useAction } from '../allocations/useAction';
import { fmtDate, humanize } from '../donations/labels';
import type { IncidentRec, Task, VolunteerProfile } from './types';
import { TaskTimeline, UnresolvedNotice } from './VolunteerPage';

function AssignRow({ t, vols, reload }: { t: Task; vols: VolunteerProfile[]; reload: () => void }) {
  const [vid, setVid] = useState(vols[0]?.id ?? '');
  const [open, setOpen] = useState(false);
  const act = useAction();
  const canAssign =
    t.provenance_status === 'VERIFIED' && ['UNASSIGNED', 'ASSIGNED', 'ACCEPTED'].includes(t.status);
  return (
    <li className="py-3 text-sm" data-testid={`admin-task-${t.id}`}>
      <p className="flex flex-wrap items-center gap-2 font-semibold">
        {t.donation_reference} · {Number(t.quantity_value)} {t.unit_code} · {t.donor.display_name} →{' '}
        {t.recipient.display_name}
        <Badge tone={t.status === 'RECEIVED' ? 'success' : 'pending'} label={humanize(t.status)} />
      </p>
      <p className="text-xs text-ink-soft">Volunteer: {t.volunteer?.display_name ?? '—'}</p>
      <p className="text-xs text-ink-soft" data-testid={`admin-task-items-${t.id}`}>
        Reserved:{' '}
        {t.items
          .map((i) => `${i.food_description} ${Number(i.reserved_quantity)} ${i.unit_code}`)
          .join(' · ') || '—'}
      </p>
      <UnresolvedNotice t={t} />
      {canAssign && vols.length > 0 && (
        <div className="mt-2 flex flex-wrap items-end gap-2">
          <SelectField
            label="Volunteer"
            value={vid}
            onChange={(e) => setVid(e.target.value)}
            data-testid={`admin-task-volunteer-${t.id}`}
          >
            {vols.map((v) => (
              <option key={v.id} value={v.id}>
                {v.display_name} · {v.service_area} · {humanize(v.vehicle_type ?? '')} ·{' '}
                {humanize(v.availability_status)}
              </option>
            ))}
          </SelectField>
          <Button size="sm" onClick={() => setOpen(true)} data-testid={`admin-task-assign-${t.id}`}>
            {t.volunteer ? 'Reassign' : 'Assign'}
          </Button>
        </div>
      )}
      <TaskTimeline t={t} />
      <ReasonDialog
        open={open}
        title="Assign volunteer"
        confirmLabel="Assign"
        onClose={() => setOpen(false)}
        busy={act.busy}
        err={act.err}
        testId="admin-assign-dialog"
        onConfirm={(reason) =>
          void act.run(
            `/admin/tasks/${t.id}/assign`,
            { body: { volunteer_profile_id: vid, reason } },
            () => {
              setOpen(false);
              reload();
            },
          )
        }
      />
    </li>
  );
}

function Volunteers({ vols, reload }: { vols: VolunteerProfile[]; reload: () => void }) {
  const act = useAction();
  const pending = vols.filter((v) => v.verification_status === 'PENDING');
  return (
    <Card title="Volunteer verification" testId="admin-volunteers">
      {pending.length === 0 ? (
        <p className="text-sm text-ink-soft">No volunteers waiting.</p>
      ) : (
        pending.map((v) => (
          <div
            key={v.id}
            className="flex flex-wrap items-center gap-2 py-2 text-sm"
            data-testid={`admin-volunteer-${v.id}`}
          >
            <span className="flex-1">
              {v.display_name} · {v.service_area} · {humanize(v.vehicle_type ?? '')}{' '}
              {v.vehicle_capacity ? `(${v.vehicle_capacity})` : ''}
            </span>
            <Button
              size="sm"
              variant="success"
              loading={act.busy}
              onClick={() =>
                void act.run(
                  `/admin/volunteers/${v.id}/verification`,
                  { body: { decision: 'ACTIVE', reason: 'Identity and transport checked' } },
                  reload,
                )
              }
              data-testid={`admin-volunteer-approve-${v.id}`}
            >
              Verify
            </Button>
            <Button
              size="sm"
              variant="ghost"
              onClick={() =>
                void act.run(
                  `/admin/volunteers/${v.id}/verification`,
                  { body: { decision: 'REJECTED', reason: 'Not verified' } },
                  reload,
                )
              }
              data-testid={`admin-volunteer-reject-${v.id}`}
            >
              Reject
            </Button>
          </div>
        ))
      )}
      <ErrorBanner err={act.err} />
    </Card>
  );
}

function Incidents() {
  const q = useApiQuery<IncidentRec[]>('/incidents');
  const act = useAction();
  const [target, setTarget] = useState<{
    i: IncidentRec;
    status: 'INVESTIGATING' | 'RESOLVED';
    release: boolean;
  } | null>(null);
  return (
    <Card title="Incidents" testId="admin-incidents">
      {q.data?.length === 0 && <EmptyState title="No incidents" />}
      {q.data?.map((i) => (
        <div
          key={i.id}
          className="flex flex-wrap items-center gap-2 border-b border-line/60 py-2 text-sm last:border-0"
          data-testid={`admin-incident-${i.id}`}
        >
          <span className="flex-1">
            <b>{humanize(i.incident_type)}</b> · {i.severity} · {i.description} ·{' '}
            {fmtDate(i.created_at)}
            {i.resolution ? ` · Resolution: ${i.resolution}` : ''}
          </span>
          <Badge
            tone={i.status === 'RESOLVED' ? 'success' : 'warning'}
            label={humanize(i.status)}
          />
          {i.status === 'OPEN' && (
            <Button
              size="sm"
              variant="secondary"
              onClick={() => setTarget({ i, status: 'INVESTIGATING', release: false })}
              data-testid={`incident-investigate-${i.id}`}
            >
              Investigate
            </Button>
          )}
          {i.status !== 'RESOLVED' && (
            <Button
              size="sm"
              onClick={() => setTarget({ i, status: 'RESOLVED', release: false })}
              data-testid={`incident-resolve-${i.id}`}
            >
              Resolve
            </Button>
          )}
          {i.status !== 'RESOLVED' && i.lot_id && (
            <Button
              size="sm"
              variant="ghost"
              title="Released only if no other unresolved incident still requires quarantine"
              onClick={() => setTarget({ i, status: 'RESOLVED', release: true })}
              data-testid={`incident-release-${i.id}`}
            >
              Resolve & release lot
            </Button>
          )}
        </div>
      ))}
      <ReasonDialog
        open={!!target}
        title={target ? `${humanize(target.status)}: ${humanize(target.i.incident_type)}` : ''}
        confirmLabel="Save"
        onClose={() => setTarget(null)}
        busy={act.busy}
        err={act.err}
        testId="incident-dialog"
        onConfirm={(note) =>
          void act.run(
            `/admin/incidents/${target!.i.id}`,
            { body: { status: target!.status, note, release_lot: target!.release } },
            () => {
              setTarget(null);
              q.reload();
            },
          )
        }
      />
    </Card>
  );
}

export function AdminLogistics() {
  const tasks = useApiQuery<Task[]>('/admin/tasks');
  const vols = useApiQuery<VolunteerProfile[]>('/admin/volunteers');
  const active = (vols.data ?? []).filter((v) => v.verification_status === 'ACTIVE');
  return (
    <div className="grid gap-6 lg:grid-cols-2" data-testid="admin-logistics">
      <Card title="Pickup tasks" testId="admin-tasks">
        {tasks.data?.length === 0 && <EmptyState title="No pickup tasks yet" />}
        {active.length === 0 && (
          <p className="text-sm text-ink-soft">No verified volunteers available to assign.</p>
        )}
        <ul className="divide-y divide-line/60">
          {tasks.data?.map((t) => (
            <AssignRow key={t.id} t={t} vols={active} reload={tasks.reload} />
          ))}
        </ul>
      </Card>
      <div className="space-y-6">
        <Volunteers vols={vols.data ?? []} reload={vols.reload} />
        <Incidents />
      </div>
    </div>
  );
}

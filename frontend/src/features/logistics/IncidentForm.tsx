import { useState } from 'react';
import { Button } from '../../components/ui/Button';
import { SelectField, TextAreaField } from '../../components/ui/Field';
import { Card } from '../../components/ui/Surface';
import { ErrorBanner } from '../allocations/actions';
import { useAction } from '../allocations/useAction';
import { humanize } from '../donations/labels';

const TYPES = [
  'FOOD_QUALITY',
  'SPOILAGE',
  'QUANTITY_DISCREPANCY',
  'MISSED_PICKUP',
  'DELIVERY_ISSUE',
];

/** Reports an incident; critical food-quality/spoilage incidents on a lot quarantine it server-side. */
export function IncidentForm({
  orgId,
  lots = [],
  tasks = [],
}: {
  orgId?: string;
  lots?: { id: string; label: string }[];
  tasks?: { id: string; label: string }[];
}) {
  const [f, setF] = useState({
    incident_type: 'FOOD_QUALITY',
    severity: 'HIGH',
    description: '',
    lot_id: '',
    task_id: '',
  });
  const [sent, setSent] = useState(false);
  const act = useAction();
  const set = (k: keyof typeof f) => (e: { target: { value: string } }) =>
    setF({ ...f, [k]: e.target.value });
  const body = {
    incident_type: f.incident_type,
    severity: f.severity,
    description: f.description.trim(),
    lot_id: f.lot_id || null,
    task_id: f.task_id || null,
  };
  return (
    <Card title="Report an incident" testId="incident-form">
      <div className="grid gap-3 sm:grid-cols-2">
        <SelectField
          label="Type"
          value={f.incident_type}
          onChange={set('incident_type')}
          data-testid="incident-type-input"
        >
          {TYPES.map((t) => (
            <option key={t} value={t}>
              {humanize(t)}
            </option>
          ))}
        </SelectField>
        <SelectField
          label="Severity"
          value={f.severity}
          onChange={set('severity')}
          data-testid="incident-severity-input"
        >
          {['LOW', 'HIGH', 'CRITICAL'].map((s) => (
            <option key={s} value={s}>
              {humanize(s)}
            </option>
          ))}
        </SelectField>
        {lots.length > 0 && (
          <SelectField
            label="Inventory lot (optional)"
            value={f.lot_id}
            onChange={set('lot_id')}
            data-testid="incident-lot-input"
          >
            <option value="">—</option>
            {lots.map((l) => (
              <option key={l.id} value={l.id}>
                {l.label}
              </option>
            ))}
          </SelectField>
        )}
        {tasks.length > 0 && (
          <SelectField
            label="Delivery (optional)"
            value={f.task_id}
            onChange={set('task_id')}
            data-testid="incident-task-input"
          >
            <option value="">—</option>
            {tasks.map((t) => (
              <option key={t.id} value={t.id}>
                {t.label}
              </option>
            ))}
          </SelectField>
        )}
        <TextAreaField
          label="What happened?"
          required
          rows={2}
          className="sm:col-span-2"
          value={f.description}
          onChange={set('description')}
          data-testid="incident-description-input"
        />
      </div>
      <div className="mt-3 space-y-2">
        <ErrorBanner err={act.err} title="Incident not reported" />
        {sent && (
          <p className="text-sm text-leaf" data-testid="incident-sent">
            Reported to administrators.
          </p>
        )}
        <Button
          variant="danger"
          loading={act.busy}
          disabled={!f.description.trim()}
          onClick={() =>
            void act.run('/incidents', { body, activeOrganizationId: orgId }, () => {
              setSent(true);
              setF({ ...f, description: '' });
            })
          }
          data-testid="incident-submit-button"
        >
          Report incident
        </Button>
      </div>
    </Card>
  );
}

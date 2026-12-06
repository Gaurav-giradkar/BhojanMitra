import { useState } from 'react';
import { Button } from '../../components/ui/Button';
import { SelectField, TextAreaField, TextField } from '../../components/ui/Field';
import { PageHeader } from '../../components/ui/PageHeader';
import { Card, EmptyState, ErrorState, Skeleton } from '../../components/ui/Surface';
import { useApiQuery } from '../../lib/useApi';
import { DonationStatusBadge } from '../donations/DonationBits';
import { EligibilityPanel } from '../donations/EligibilityPanel';
import { ITEM_FIELD_LABEL, fmtDate, qtyText } from '../donations/labels';
import type { DonationDetail, DonationRow, ItemField } from '../donations/types';
import { ErrorBanner } from './actions';
import { useAction } from './useAction';

type Decision = 'APPROVE' | 'REJECT' | 'REQUEST_INFORMATION';
const FIELDS = Object.keys(ITEM_FIELD_LABEL) as ItemField[];

function ReviewForm({ d, onDone }: { d: DonationDetail; onDone: () => void }) {
  const [decision, setDecision] = useState<Decision>('APPROVE');
  const [reason, setReason] = useState('');
  const [fields, setFields] = useState<ItemField[]>([]);
  const [question, setQuestion] = useState('');
  const act = useAction();
  const hasFail = d.eligibility_checks[0]?.rule_results.some((r) => r.result === 'FAIL');
  const body = {
    decision,
    reason: reason.trim(),
    policy_version: d.policy_version,
    requested_information:
      decision === 'REQUEST_INFORMATION'
        ? { item_fields: fields, declaration_codes: [], question: question.trim() || null }
        : null,
  };
  return (
    <div className="space-y-4" data-testid="admin-review-form">
      <SelectField
        label="Decision"
        value={decision}
        onChange={(e) => setDecision(e.target.value as Decision)}
        data-testid="admin-review-decision-input"
      >
        <option value="APPROVE" disabled={hasFail}>
          Approve (food is eligible)
        </option>
        <option value="REJECT">Reject</option>
        <option value="REQUEST_INFORMATION">Request more information</option>
      </SelectField>
      {decision === 'REQUEST_INFORMATION' && (
        <div className="space-y-2">
          {FIELDS.map((f) => (
            <label key={f} className="flex items-center gap-2 text-sm">
              <input
                type="checkbox"
                checked={fields.includes(f)}
                onChange={(e) =>
                  setFields((s) => (e.target.checked ? [...s, f] : s.filter((x) => x !== f)))
                }
                data-testid={`admin-review-field-${f}`}
              />
              {ITEM_FIELD_LABEL[f]}
            </label>
          ))}
          <TextField
            label="Question for the donor"
            value={question}
            maxLength={1000}
            onChange={(e) => setQuestion(e.target.value)}
            data-testid="admin-review-question-input"
          />
        </div>
      )}
      <TextAreaField
        label="Reason (recorded)"
        required
        rows={2}
        maxLength={2000}
        value={reason}
        onChange={(e) => setReason(e.target.value)}
        data-testid="admin-review-reason-input"
      />
      <ErrorBanner err={act.err} title="Decision not recorded" />
      <Button
        loading={act.busy}
        disabled={!reason.trim()}
        onClick={() =>
          void act.run(`/admin/donations/${d.id}/eligibility-reviews`, { body }, onDone)
        }
        data-testid="admin-review-submit-button"
      >
        Record decision
      </Button>
    </div>
  );
}

function Review({ id, onDone }: { id: string; onDone: () => void }) {
  const q = useApiQuery<DonationDetail>(`/donations/${id}`);
  if (q.loading) return <Skeleton rows={3} />;
  if (q.error) return <ErrorState error={q.error} onRetry={q.reload} />;
  const d = q.data!;
  return (
    <div className="grid gap-6 lg:grid-cols-[1fr_360px]">
      <div className="space-y-3">
        <Card title="Items">
          {d.items.map((it, i) => (
            <p key={it.id} className="text-sm">
              {i + 1}. {it.food_description} · {Number(it.quantity_value)} {it.unit_code} · prepared{' '}
              {fmtDate(it.prepared_at)} · use by {fmtDate(it.declared_use_by_at)}
            </p>
          ))}
        </Card>
        <EligibilityPanel d={d} />
      </div>
      <Card title="Decision">
        <ReviewForm d={d} onDone={onDone} />
      </Card>
    </div>
  );
}

export function AdminEligibilityPage() {
  const q = useApiQuery<(DonationRow & { donor_organization_name: string })[]>(
    '/admin/eligibility-reviews?state=OPEN',
  );
  const [open, setOpen] = useState<string | null>(null);
  return (
    <div data-testid="admin-eligibility-page">
      <PageHeader
        title="Eligibility reviews"
        crumbs={[{ label: 'Operations', to: '/admin' }, { label: 'Eligibility reviews' }]}
        description="Donations whose eligibility check needs a human decision. Failed mandatory rules cannot be approved."
      />
      {q.loading && !q.data && <Skeleton rows={3} />}
      {q.error && <ErrorState error={q.error} onRetry={q.reload} />}
      {q.data?.length === 0 && (
        <EmptyState title="No open reviews" testId="admin-eligibility-empty" />
      )}
      <div className="space-y-4">
        {q.data?.map((d) => (
          <Card
            key={d.id}
            testId={`admin-review-${d.id}`}
            title={`${d.reference} · ${d.food_description ?? ''}`}
            actions={
              <Button
                size="sm"
                variant="secondary"
                onClick={() => setOpen(open === d.id ? null : d.id)}
                data-testid={`admin-review-open-${d.id}`}
              >
                {open === d.id ? 'Close' : 'Review'}
              </Button>
            }
          >
            <p className="flex flex-wrap items-center gap-2 text-sm text-ink-soft">
              <DonationStatusBadge status={d.status} /> {d.donor_organization_name} ·{' '}
              {qtyText(d.quantities)} · policy {d.policy_version} · review {d.review_status}
            </p>
            {open === d.id && (
              <div className="mt-4">
                <Review
                  id={d.id}
                  onDone={() => {
                    setOpen(null);
                    q.reload();
                  }}
                />
              </div>
            )}
          </Card>
        ))}
      </div>
    </div>
  );
}

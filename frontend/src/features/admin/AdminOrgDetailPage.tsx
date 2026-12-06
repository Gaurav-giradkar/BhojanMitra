import { useState } from 'react';
import { useParams } from 'react-router-dom';
import { Button } from '../../components/ui/Button';
import { Dialog } from '../../components/ui/Dialog';
import { TextAreaField } from '../../components/ui/Field';
import { PageHeader } from '../../components/ui/PageHeader';
import { Banner, Card, ErrorState, Skeleton } from '../../components/ui/Surface';
import { ApiError, apiRequest } from '../../lib/apiClient';
import { useApiQuery } from '../../lib/useApi';
import type { Decision, Member, Organization, ReviewState } from '../../types/api';
import { MembersCard, OrgDetailsCard, VerificationTimeline } from '../organizations/OrgPanels';

const ACTIONS: Record<
  Decision,
  {
    label: string;
    variant: 'success' | 'danger' | 'secondary';
    reason: 'required' | 'optional';
    done: string;
  }
> = {
  APPROVE: {
    label: 'Approve',
    variant: 'success',
    reason: 'optional',
    done: 'Organization approved and activated.',
  },
  REQUEST_INFORMATION: {
    label: 'Request information',
    variant: 'secondary',
    reason: 'optional',
    done: 'Information request sent to the organization.',
  },
  REJECT: {
    label: 'Reject',
    variant: 'danger',
    reason: 'required',
    done: 'Registration rejected.',
  },
  SUSPEND: {
    label: 'Suspend',
    variant: 'danger',
    reason: 'required',
    done: 'Organization suspended.',
  },
  REINSTATE: {
    label: 'Reinstate',
    variant: 'success',
    reason: 'required',
    done: 'Organization reinstated.',
  },
};

/** Mirrors the backend transition table; the server still validates every decision. */
const ALLOWED: Record<ReviewState, Decision[]> = {
  PENDING_VERIFICATION: ['APPROVE', 'REQUEST_INFORMATION', 'REJECT'],
  INFORMATION_PROVIDED: ['APPROVE', 'REQUEST_INFORMATION', 'REJECT'],
  INFORMATION_REQUESTED: ['APPROVE', 'REQUEST_INFORMATION', 'REJECT'],
  VERIFIED_ACTIVE: ['SUSPEND'],
  VERIFIED_INACTIVE: [],
  SUSPENDED: ['REINSTATE'],
  REJECTED: [],
};

function DecisionPanel({ org, onDone }: { org: Organization; onDone: (msg: string) => void }) {
  const [decision, setDecision] = useState<Decision | null>(null);
  const [reason, setReason] = useState('');
  const [busy, setBusy] = useState(false);
  const [err, setErr] = useState<ApiError | null>(null);
  const allowed = ALLOWED[org.review_state] ?? [];
  const cfg = decision ? ACTIONS[decision] : null;
  const close = () => {
    setDecision(null);
    setReason('');
    setErr(null);
  };

  const submit = async () => {
    if (!decision) return;
    setBusy(true);
    setErr(null);
    try {
      await apiRequest(`/admin/organizations/${org.id}/verification-decisions`, {
        method: 'POST',
        body: { decision, reason: reason.trim() || null, reference_ids: [] },
      });
      onDone(ACTIONS[decision].done);
      close();
    } catch (x) {
      setErr(x instanceof ApiError ? x : new ApiError(0, 'UNKNOWN', String(x)));
    } finally {
      setBusy(false);
    }
  };

  return (
    <Card title="Decision" testId="decision-panel">
      {allowed.length === 0 ? (
        <p className="text-sm text-ink-soft" data-testid="decision-none">
          No decisions are available for this status.
        </p>
      ) : (
        <div className="flex flex-col gap-2">
          {allowed.map((d) => (
            <Button
              key={d}
              variant={ACTIONS[d].variant}
              onClick={() => setDecision(d)}
              data-testid={`decision-${d.toLowerCase().replace('_', '-')}-button`}
            >
              {ACTIONS[d].label}
            </Button>
          ))}
        </div>
      )}
      <Dialog
        open={!!decision}
        title={`${cfg?.label ?? ''}: ${org.display_name}`}
        onClose={close}
        testId="decision-dialog"
      >
        <div className="space-y-4">
          <TextAreaField
            label={cfg?.reason === 'required' ? 'Reason' : 'Message to the organization'}
            required={cfg?.reason === 'required'}
            value={reason}
            onChange={(e) => setReason(e.target.value)}
            maxLength={2000}
            data-testid="decision-reason-input"
            hint={
              cfg?.reason === 'required'
                ? 'Recorded in the verification history and sent to the organization.'
                : 'Optional. Recorded in the verification history.'
            }
          />
          {err && (
            <Banner
              tone="danger"
              title={
                err.status === 409
                  ? 'Status changed — refresh and try again'
                  : 'Decision not recorded'
              }
              testId="decision-error"
            >
              {err.message} <code className="font-mono text-xs">({err.code})</code>
            </Banner>
          )}
          <div className="flex justify-end gap-2">
            <Button variant="ghost" onClick={close} disabled={busy}>
              Cancel
            </Button>
            <Button
              variant={cfg?.variant === 'secondary' ? 'primary' : cfg?.variant}
              loading={busy}
              disabled={cfg?.reason === 'required' && !reason.trim()}
              onClick={() => void submit()}
              data-testid="decision-confirm-button"
            >
              Confirm {cfg?.label.toLowerCase()}
            </Button>
          </div>
        </div>
      </Dialog>
    </Card>
  );
}

export function AdminOrgDetailPage() {
  const { id } = useParams();
  const q = useApiQuery<Organization>(`/organizations/${id}`);
  const members = useApiQuery<Member[]>(`/organizations/${id}/members`);
  const [done, setDone] = useState<string | null>(null);
  if (q.loading && !q.data) return <Skeleton rows={6} />;
  if (q.error) return <ErrorState error={q.error} onRetry={q.reload} />;
  const org = q.data!;
  return (
    <div data-testid="admin-org-detail-page">
      <PageHeader
        title={org.display_name}
        crumbs={[
          { label: 'Admin' },
          { label: 'Verification queue', to: '/admin/organizations' },
          { label: org.display_name },
        ]}
      />
      {done && (
        <div className="mb-4">
          <Banner tone="success" title={done} testId="decision-success" />
        </div>
      )}
      <div className="grid gap-6 lg:grid-cols-[1fr_340px]">
        <div className="space-y-6">
          <OrgDetailsCard org={org} showCodes />
          {members.data && <MembersCard members={members.data} />}
        </div>
        <div className="space-y-6">
          <DecisionPanel
            org={org}
            onDone={(m) => {
              setDone(m);
              q.reload();
            }}
          />
          <VerificationTimeline events={org.verification_history ?? []} />
        </div>
      </div>
    </div>
  );
}

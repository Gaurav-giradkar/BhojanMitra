import { Ban, Pencil, RefreshCw, Send } from 'lucide-react';
import { useRef, useState } from 'react';
import { Link } from 'react-router-dom';
import { Button } from '../../components/ui/Button';
import { Dialog } from '../../components/ui/Dialog';
import { TextAreaField } from '../../components/ui/Field';
import { Banner } from '../../components/ui/Surface';
import { ApiError, apiRequest } from '../../lib/apiClient';
import { newIdempotencyKey } from '../../lib/useApi';
import { CANCELLABLE } from './labels';
import type { DonationDetail } from './types';

const toErr = (x: unknown) => (x instanceof ApiError ? x : new ApiError(0, 'UNKNOWN', String(x)));

function CancelDialog({
  d,
  orgId,
  open,
  onClose,
  onDone,
}: {
  d: DonationDetail;
  orgId: string;
  open: boolean;
  onClose: () => void;
  onDone: () => void;
}) {
  const [reason, setReason] = useState('');
  const [busy, setBusy] = useState(false);
  const [err, setErr] = useState<ApiError | null>(null);
  const needsReason = d.status !== 'DRAFT';
  const confirm = async () => {
    if (busy) return;
    setBusy(true);
    setErr(null);
    try {
      await apiRequest(`/donations/${d.id}/cancel`, {
        method: 'POST',
        body: { reason: reason.trim() || null },
        activeOrganizationId: orgId,
      });
      onClose();
      onDone();
    } catch (x) {
      setErr(toErr(x));
    } finally {
      setBusy(false);
    }
  };
  return (
    <Dialog
      open={open}
      title={`Cancel ${d.reference}?`}
      onClose={onClose}
      testId="cancel-donation-dialog"
    >
      <div className="space-y-4">
        <p className="text-sm text-ink-soft">Cancelling cannot be undone.</p>
        <TextAreaField
          label="Reason"
          required={needsReason}
          rows={3}
          maxLength={1000}
          value={reason}
          onChange={(e) => setReason(e.target.value)}
          data-testid="cancel-reason-input"
        />
        {err && <Banner tone="danger" title={err.message} testId="cancel-error" />}
        <div className="flex justify-end gap-2">
          <Button variant="ghost" onClick={onClose}>
            Keep donation
          </Button>
          <Button
            variant="danger"
            loading={busy}
            disabled={needsReason && !reason.trim()}
            onClick={() => void confirm()}
            data-testid="cancel-confirm-button"
          >
            Cancel donation
          </Button>
        </div>
      </div>
    </Dialog>
  );
}

export function DonationActions({
  d,
  orgId,
  onChange,
}: {
  d: DonationDetail;
  orgId: string;
  onChange: () => void;
}) {
  const [cancelOpen, setCancelOpen] = useState(false);
  const [busy, setBusy] = useState(false);
  const [err, setErr] = useState<ApiError | null>(null);
  const key = useRef(newIdempotencyKey());
  const canSubmit = d.next_action === 'COMPLETE_AND_SUBMIT' || d.next_action === 'RUN_ELIGIBILITY';
  const submit = async () => {
    if (busy) return;
    setBusy(true);
    setErr(null);
    try {
      await apiRequest(`/donations/${d.id}/submit`, {
        method: 'POST',
        idempotencyKey: key.current,
        activeOrganizationId: orgId,
      });
      onChange();
    } catch (x) {
      const e = toErr(x);
      if (e.status !== 0) key.current = newIdempotencyKey();
      setErr(e);
    } finally {
      setBusy(false);
    }
  };
  return (
    <div className="space-y-3">
      <div className="flex flex-wrap gap-2">
        {d.status === 'DRAFT' && (
          <Link to={`/donor/donations/${d.id}/edit`}>
            <Button variant="secondary" icon={<Pencil size={16} />} data-testid="edit-draft-button">
              Edit draft
            </Button>
          </Link>
        )}
        {canSubmit && (
          <Button
            icon={d.status === 'DRAFT' ? <Send size={16} /> : <RefreshCw size={16} />}
            loading={busy}
            onClick={() => void submit()}
            data-testid="detail-submit-button"
          >
            {d.status === 'DRAFT' ? 'Submit donation' : 'Run eligibility check'}
          </Button>
        )}
        {CANCELLABLE.includes(d.status) && (
          <Button
            variant="ghost"
            icon={<Ban size={16} />}
            onClick={() => setCancelOpen(true)}
            data-testid="cancel-donation-button"
          >
            Cancel donation
          </Button>
        )}
      </div>
      {err && (
        <Banner tone="danger" title="Not submitted" testId="detail-submit-error">
          {err.message} {err.details.map((x) => x.reason).join(' ')}{' '}
          <code className="font-mono text-xs">({err.code})</code>
        </Banner>
      )}
      <CancelDialog
        d={d}
        orgId={orgId}
        open={cancelOpen}
        onClose={() => setCancelOpen(false)}
        onDone={onChange}
      />
    </div>
  );
}

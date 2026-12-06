import { Ban, Pencil, RefreshCw, Send } from 'lucide-react';
import { useRef, useState } from 'react';
import { Link } from 'react-router-dom';
import { Button } from '../../components/ui/Button';
import { Dialog } from '../../components/ui/Dialog';
import { TextAreaField } from '../../components/ui/Field';
import { Banner } from '../../components/ui/Surface';
import { ApiError, apiRequest } from '../../lib/apiClient';
import { newIdempotencyKey, useApiQuery } from '../../lib/useApi';
import { CANCELLABLE } from './labels';
import type { ActivePolicy, DonationDetail } from './types';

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

/** Lets the donor confirm the now-published policy's declarations before the check runs. */
function RerunDialog({
  d,
  open,
  busy,
  onClose,
  onConfirm,
}: {
  d: DonationDetail;
  open: boolean;
  busy: boolean;
  onClose: () => void;
  onConfirm: (codes: string[]) => void;
}) {
  const policy = useApiQuery<ActivePolicy | null>(open ? '/eligibility-policy/active' : null);
  const [codes, setCodes] = useState<string[]>(d.declaration_codes);
  const cats = new Set(d.items.map((i) => i.food_category_code));
  const decls = (policy.data?.declarations ?? []).filter(
    (x) => !x.category_codes.length || x.category_codes.some((c) => cats.has(c)),
  );
  return (
    <Dialog open={open} title="Run eligibility check" onClose={onClose} testId="rerun-dialog">
      <div className="space-y-4">
        <p className="text-sm text-ink-soft">
          Policy {policy.data?.version ?? '…'} will be applied. Confirm the declarations that are
          true for this food; unconfirmed mandatory declarations make the donation ineligible.
        </p>
        {decls.map((x) => (
          <label key={x.code} className="flex items-start gap-3 text-sm">
            <input
              type="checkbox"
              className="mt-1 h-4 w-4"
              checked={codes.includes(x.code)}
              onChange={(e) =>
                setCodes((s) => (e.target.checked ? [...s, x.code] : s.filter((c) => c !== x.code)))
              }
              data-testid={`rerun-declaration-${x.code}-checkbox`}
            />
            <span>{x.text}</span>
          </label>
        ))}
        {policy.error && <Banner tone="danger" title={policy.error.message} />}
        <div className="flex justify-end gap-2">
          <Button variant="ghost" onClick={onClose}>
            Not now
          </Button>
          <Button
            loading={busy}
            disabled={policy.loading || !!policy.error}
            onClick={() => onConfirm(codes.filter((c) => decls.some((x) => x.code === c)))}
            data-testid="rerun-confirm-button"
          >
            Run check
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
  const rerun = d.next_action === 'RUN_ELIGIBILITY';
  const canSubmit = d.next_action === 'COMPLETE_AND_SUBMIT' || rerun;
  const [rerunOpen, setRerunOpen] = useState(false);
  const submit = async (codes?: string[]) => {
    if (busy) return;
    setBusy(true);
    setErr(null);
    try {
      await apiRequest(`/donations/${d.id}/submit`, {
        method: 'POST',
        body: codes ? { declaration_codes: codes } : undefined,
        idempotencyKey: key.current,
        activeOrganizationId: orgId,
      });
      setRerunOpen(false);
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
            onClick={() => (rerun ? setRerunOpen(true) : void submit())}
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
      {rerun && (
        <RerunDialog
          d={d}
          open={rerunOpen}
          busy={busy}
          onClose={() => setRerunOpen(false)}
          onConfirm={(codes) => void submit(codes)}
        />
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

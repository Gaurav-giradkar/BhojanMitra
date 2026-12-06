import { useState, type ReactNode } from 'react';
import { Button } from '../../components/ui/Button';
import { Dialog } from '../../components/ui/Dialog';
import { TextAreaField } from '../../components/ui/Field';
import { Banner } from '../../components/ui/Surface';
import type { ApiError } from '../../lib/apiClient';

export function ErrorBanner({
  err,
  title = 'Action failed',
}: {
  err: ApiError | null;
  title?: string;
}) {
  if (!err) return null;
  return (
    <Banner tone="danger" title={title} testId="action-error">
      {err.message} {err.details.map((d) => d.reason).join(' ')}{' '}
      <code className="font-mono text-xs">({err.code})</code>
    </Banner>
  );
}

/** Dialog asking for a reason before a decision is sent. */
export function ReasonDialog({
  open,
  title,
  required = true,
  confirmLabel,
  onClose,
  onConfirm,
  busy,
  err,
  children,
  testId,
}: {
  open: boolean;
  title: string;
  required?: boolean;
  confirmLabel: string;
  onClose: () => void;
  onConfirm: (reason: string) => void;
  busy: boolean;
  err: ApiError | null;
  children?: ReactNode;
  testId: string;
}) {
  const [reason, setReason] = useState('');
  return (
    <Dialog open={open} title={title} onClose={onClose} testId={testId}>
      <div className="space-y-4">
        {children}
        <TextAreaField
          label="Reason"
          required={required}
          rows={3}
          maxLength={2000}
          value={reason}
          onChange={(e) => setReason(e.target.value)}
          data-testid={`${testId}-reason-input`}
        />
        <ErrorBanner err={err} />
        <div className="flex justify-end gap-2">
          <Button variant="ghost" onClick={onClose}>
            Close
          </Button>
          <Button
            loading={busy}
            disabled={required && !reason.trim()}
            onClick={() => onConfirm(reason.trim())}
            data-testid={`${testId}-confirm-button`}
          >
            {confirmLabel}
          </Button>
        </div>
      </div>
    </Dialog>
  );
}

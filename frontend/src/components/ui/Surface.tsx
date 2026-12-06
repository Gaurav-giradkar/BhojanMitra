import { AlertTriangle, CheckCircle2, Info, OctagonAlert, RefreshCw } from 'lucide-react';
import type { ReactNode } from 'react';
import type { ApiError } from '../../lib/apiClient';
import { Button } from './Button';

export function Card({
  title,
  actions,
  children,
  className = '',
  testId,
}: {
  title?: ReactNode;
  actions?: ReactNode;
  children: ReactNode;
  className?: string;
  testId?: string;
}) {
  return (
    <section className={`rounded-xl border border-line bg-card ${className}`} data-testid={testId}>
      {(title || actions) && (
        <header className="flex items-center justify-between gap-3 border-b border-line/70 px-5 py-3.5">
          {title && <h2 className="font-display text-lg font-semibold">{title}</h2>}
          {actions}
        </header>
      )}
      <div className="px-5 py-4">{children}</div>
    </section>
  );
}

type Tone = 'info' | 'warning' | 'danger' | 'success';
const TONES: Record<Tone, { cls: string; Icon: typeof Info }> = {
  info: { cls: 'border-sky-200 bg-sky-50 text-sky-900', Icon: Info },
  warning: { cls: 'border-turmeric/40 bg-turmeric-soft text-[#6b4708]', Icon: AlertTriangle },
  danger: { cls: 'border-chili/30 bg-chili-soft text-chili', Icon: OctagonAlert },
  success: { cls: 'border-leaf/30 bg-leaf-soft text-leaf', Icon: CheckCircle2 },
};

export function Banner({
  tone,
  title,
  children,
  action,
  testId,
}: {
  tone: Tone;
  title: string;
  children?: ReactNode;
  action?: ReactNode;
  testId?: string;
}) {
  const { cls, Icon } = TONES[tone];
  return (
    <div
      role={tone === 'danger' ? 'alert' : 'status'}
      className={`flex flex-col gap-3 rounded-xl border px-4 py-3 sm:flex-row sm:items-start ${cls}`}
      data-testid={testId}
    >
      <Icon size={18} className="mt-0.5 shrink-0" aria-hidden />
      <div className="min-w-0 flex-1">
        <p className="font-semibold">{title}</p>
        {children && <div className="mt-0.5 text-sm opacity-90">{children}</div>}
      </div>
      {action}
    </div>
  );
}

export function Skeleton({ rows = 3 }: { rows?: number }) {
  return (
    <div className="space-y-3" aria-busy="true" aria-label="Loading" data-testid="loading-skeleton">
      {Array.from({ length: rows }, (_, i) => (
        <div key={i} className="h-12 animate-pulse rounded-lg bg-paper-deep" />
      ))}
    </div>
  );
}

export function EmptyState({
  title,
  children,
  action,
  testId,
}: {
  title: string;
  children?: ReactNode;
  action?: ReactNode;
  testId?: string;
}) {
  return (
    <div
      className="rounded-xl border border-dashed border-line bg-card px-6 py-10 text-center"
      data-testid={testId}
    >
      <p className="font-display text-lg font-semibold">{title}</p>
      {children && <p className="mx-auto mt-1 max-w-md text-sm text-ink-soft">{children}</p>}
      {action && <div className="mt-5 flex justify-center">{action}</div>}
    </div>
  );
}

export function ErrorState({ error, onRetry }: { error: ApiError; onRetry?: () => void }) {
  const title =
    error.status === 403
      ? 'You do not have permission to view this'
      : error.status === 404
        ? 'Not found'
        : error.status === 0
          ? 'Could not reach the server'
          : 'Something went wrong loading this';
  return (
    <Banner
      tone="danger"
      title={title}
      testId="error-state"
      action={
        onRetry && (
          <Button variant="secondary" size="sm" icon={<RefreshCw size={14} />} onClick={onRetry}>
            Retry
          </Button>
        )
      }
    >
      {error.message} <code className="font-mono text-xs">({error.code})</code>
    </Banner>
  );
}

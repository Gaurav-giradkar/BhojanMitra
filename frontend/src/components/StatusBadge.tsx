import type { CheckStatus } from '../types/api';

const STYLES: Record<CheckStatus, { label: string; cls: string; mark: string }> = {
  ok: { label: 'OK', cls: 'bg-leaf-soft text-leaf border-leaf/25', mark: '●' },
  error: { label: 'Error', cls: 'bg-chili-soft text-chili border-chili/25', mark: '■' },
  not_configured: {
    label: 'Not configured',
    cls: 'bg-turmeric-soft text-[#7a520c] border-turmeric/40',
    mark: '▲',
  },
  unknown: { label: 'Unknown', cls: 'bg-paper-deep text-ink-soft border-line', mark: '○' },
};

/** Status is communicated by text and shape, never by colour alone (UI_UX §12). */
export function StatusBadge({ status, testId }: { status: CheckStatus; testId?: string }) {
  const s = STYLES[status] ?? STYLES.unknown;
  return (
    <span
      data-testid={testId}
      className={`inline-flex items-center gap-1.5 rounded-full border px-2.5 py-1 text-xs font-semibold ${s.cls}`}
    >
      <span aria-hidden className="text-[9px]">
        {s.mark}
      </span>
      {s.label}
    </span>
  );
}

import type { ReviewState } from '../../types/api';
import { REVIEW_STATE, type Tone } from './labels';

const TONE: Record<Tone, string> = {
  neutral: 'bg-paper-deep text-ink-soft border-line',
  pending: 'bg-sky-50 text-sky-900 border-sky-200',
  warning: 'bg-turmeric-soft text-[#6b4708] border-turmeric/40',
  success: 'bg-leaf-soft text-leaf border-leaf/30',
  danger: 'bg-chili-soft text-chili border-chili/30',
};
const MARK: Record<Tone, string> = {
  neutral: '○',
  pending: '◐',
  warning: '▲',
  success: '●',
  danger: '■',
};

/** Readable label + shape + colour (never colour alone); canonical code available via title. */
export function Badge({
  tone,
  label,
  code,
  testId,
}: {
  tone: Tone;
  label: string;
  code?: string;
  testId?: string;
}) {
  return (
    <span
      title={code}
      data-testid={testId}
      className={`inline-flex items-center gap-1.5 whitespace-nowrap rounded-full border px-2.5 py-0.5 text-xs font-semibold ${TONE[tone]}`}
    >
      <span aria-hidden className="text-[9px]">
        {MARK[tone]}
      </span>
      {label}
    </span>
  );
}

export function ReviewStateBadge({ state, testId }: { state: ReviewState; testId?: string }) {
  const s = REVIEW_STATE[state] ?? { label: state, tone: 'neutral' as Tone };
  return <Badge tone={s.tone} label={s.label} code={state} testId={testId} />;
}

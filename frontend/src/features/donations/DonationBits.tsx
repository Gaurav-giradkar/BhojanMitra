import { ChevronRight } from 'lucide-react';
import { Link } from 'react-router-dom';
import { Badge } from '../../components/ui/Badge';
import { DONATION_STATUS, RESULT, fmtDate, qtyText } from './labels';
import type { DonationRow, DonationStatus, EligibilityResult } from './types';

export function DonationStatusBadge({
  status,
  testId,
}: {
  status: DonationStatus;
  testId?: string;
}) {
  const s = DONATION_STATUS[status] ?? { label: status, tone: 'neutral' as const };
  return <Badge tone={s.tone} label={s.label} code={status} testId={testId} />;
}

export function ResultBadge({ result, testId }: { result: EligibilityResult; testId?: string }) {
  const s = RESULT[result];
  return <Badge tone={s.tone} label={s.label} code={result} testId={testId} />;
}

export function DonationRows({ rows }: { rows: DonationRow[] }) {
  return (
    <ul
      className="divide-y divide-line/70 rounded-xl border border-line bg-card"
      data-testid="donation-rows"
    >
      {rows.map((d) => (
        <li key={d.id}>
          <Link
            to={`/donor/donations/${d.id}`}
            className="flex items-center gap-4 px-5 py-4 transition-colors hover:bg-paper-deep/50"
            data-testid={`donation-row-${d.id}`}
          >
            <div className="min-w-0 flex-1">
              <p className="flex flex-wrap items-center gap-2">
                <span className="font-mono text-xs text-ink-soft">{d.reference}</span>
                <span className="truncate font-semibold">{d.food_description ?? 'Untitled'}</span>
                {d.item_count > 1 && (
                  <span className="text-xs text-ink-soft">+{d.item_count - 1} more items</span>
                )}
              </p>
              <p className="mt-0.5 text-sm text-ink-soft">
                {qtyText(d.quantities)} · Pickup {fmtDate(d.available_from)} –{' '}
                {fmtDate(d.available_until)}
              </p>
            </div>
            {d.next_action === 'PROVIDE_INFORMATION' && (
              <Badge
                tone="warning"
                label="Response needed"
                testId={`donation-row-action-${d.id}`}
              />
            )}
            {d.next_action === 'RUN_ELIGIBILITY' && (
              <Badge tone="pending" label="Ready to check" testId={`donation-row-action-${d.id}`} />
            )}
            <DonationStatusBadge status={d.status} testId={`donation-row-status-${d.id}`} />
            <ChevronRight size={16} className="shrink-0 text-ink-soft" aria-hidden />
          </Link>
        </li>
      ))}
    </ul>
  );
}

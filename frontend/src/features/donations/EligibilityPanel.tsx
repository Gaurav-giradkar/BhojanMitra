import { Badge } from '../../components/ui/Badge';
import { Banner, Card } from '../../components/ui/Surface';
import { ResultBadge } from './DonationBits';
import { fmtDate, humanize } from './labels';
import type { DonationDetail, EligibilityCheck } from './types';

function RuleTable({ check, items }: { check: EligibilityCheck; items: DonationDetail['items'] }) {
  if (!check.rule_results.length)
    return <p className="text-sm text-ink-soft">No rules were evaluated for this check.</p>;
  return (
    <ul
      className="divide-y divide-line/70 rounded-lg border border-line/70"
      data-testid={`rule-results-${check.id}`}
    >
      {check.rule_results.map((r, i) => (
        <li
          key={i}
          className="flex flex-col gap-1 px-3 py-2.5 text-sm sm:flex-row sm:items-start sm:gap-3"
        >
          <ResultBadge result={r.result} />
          <div className="min-w-0 flex-1">
            <p>{r.safe_message}</p>
            <p className="text-xs text-ink-soft">
              <code className="font-mono">{r.rule_code}</code> · {humanize(r.reason_code)}
              {r.item_index != null &&
                ` · Item ${r.item_index + 1}: ${items[r.item_index]?.food_description ?? ''}`}
            </p>
          </div>
        </li>
      ))}
    </ul>
  );
}

function CheckBlock({ check, items }: { check: EligibilityCheck; items: DonationDetail['items'] }) {
  return (
    <div className="space-y-3">
      <div className="flex flex-wrap items-center gap-2 text-sm">
        <ResultBadge result={check.overall_result} testId={`check-result-${check.id}`} />
        <span className="text-ink-soft">
          Policy {check.policy_version} · {fmtDate(check.created_at)}
        </span>
        {check.review_status !== 'NOT_REQUIRED' && (
          <Badge
            tone="neutral"
            label={`Review: ${humanize(check.review_status)}`}
            code={check.review_status}
          />
        )}
      </div>
      {check.review_reason && (
        <p className="text-sm">
          <span className="font-semibold">Reviewer note:</span> {check.review_reason}
        </p>
      )}
      <RuleTable check={check} items={items} />
    </div>
  );
}

export function EligibilityPanel({ d }: { d: DonationDetail }) {
  const [latest, ...older] = d.eligibility_checks;
  return (
    <Card title="Eligibility" testId="eligibility-panel">
      {!latest ? (
        <p className="text-sm text-ink-soft">
          Not checked yet. Eligibility is evaluated when you submit.
        </p>
      ) : (
        <div className="space-y-4">
          {latest.overall_result === 'FAIL' && (
            <Banner
              tone="danger"
              title="A mandatory eligibility rule failed"
              testId="eligibility-fail-banner"
            >
              This donation cannot be approved or resubmitted. Create a new donation if the food
              situation changes.
            </Banner>
          )}
          {latest.policy_version === 'NONE' && (
            <Banner tone="info" title="No eligibility policy was published at submission">
              The donation stays pending until an administrator publishes a policy.
            </Banner>
          )}
          <CheckBlock check={latest} items={d.items} />
          {older.length > 0 && (
            <details className="rounded-lg border border-line/70 px-3 py-2">
              <summary
                className="cursor-pointer text-sm font-semibold"
                data-testid="older-checks-toggle"
              >
                Earlier checks ({older.length})
              </summary>
              <div className="mt-3 space-y-5">
                {older.map((c) => (
                  <CheckBlock key={c.id} check={c} items={d.items} />
                ))}
              </div>
            </details>
          )}
        </div>
      )}
    </Card>
  );
}

export function Timeline({ d }: { d: DonationDetail }) {
  return (
    <Card title="Status history" testId="donation-timeline">
      <ol className="space-y-3">
        {d.timeline.map((e, i) => (
          <li key={i} className="border-l-2 border-line pl-3 text-sm">
            <p className="font-semibold">
              {humanize(e.event_type)}
              {e.to_status && (
                <span className="font-normal text-ink-soft">
                  {' '}
                  · {e.from_status ? `${humanize(e.from_status)} → ` : ''}
                  {humanize(e.to_status)}
                </span>
              )}
            </p>
            <p className="text-xs text-ink-soft">
              {fmtDate(e.created_at)} · {e.actor_display_name ?? humanize(e.actor_type)}
            </p>
            {e.reason && <p className="mt-0.5">{e.reason}</p>}
          </li>
        ))}
      </ol>
    </Card>
  );
}

import { ReviewStateBadge } from '../../components/ui/Badge';
import { ORG_TYPE_LABEL } from '../../components/ui/labels';
import { Card } from '../../components/ui/Surface';
import type { Member, Organization, VerificationEvent } from '../../types/api';

const DECISION_LABEL: Record<string, string> = {
  APPROVE: 'Approved',
  REJECT: 'Rejected',
  REQUEST_INFORMATION: 'More information requested',
  SUSPEND: 'Suspended',
  REINSTATE: 'Reinstated',
};

export function OrgDetailsCard({
  org,
  showCodes = false,
}: {
  org: Organization;
  showCodes?: boolean;
}) {
  const a = org.address;
  const rows: [string, string][] = [
    ['Type', ORG_TYPE_LABEL[org.organization_type]],
    ['Legal name', org.legal_name],
    ['Registration / reference', org.registration_reference ?? '—'],
    ['Email', org.email ?? '—'],
    ['Phone', org.phone ?? '—'],
    [
      'Address',
      [a.line1, a.line2, a.locality, a.city, a.region, a.postal_code, a.country_code]
        .filter(Boolean)
        .join(', '),
    ],
    [
      'Location',
      org.location
        ? `${org.location.latitude.toFixed(5)}, ${org.location.longitude.toFixed(5)}`
        : 'Not provided',
    ],
    ['Registered', new Date(org.created_at).toLocaleString()],
  ];
  return (
    <Card
      title="Organization details"
      actions={<ReviewStateBadge state={org.review_state} testId="org-review-state" />}
      testId="org-details-card"
    >
      <dl className="divide-y divide-line/70">
        {rows.map(([k, v]) => (
          <div key={k} className="grid gap-1 py-2.5 sm:grid-cols-[200px_1fr]">
            <dt className="text-sm text-ink-soft">{k}</dt>
            <dd className="text-sm font-medium break-words">{v}</dd>
          </div>
        ))}
      </dl>
      {showCodes && (
        <p className="mt-3 font-mono text-[11px] text-ink-soft" data-testid="org-status-codes">
          verification={org.verification_status} · operational={org.operational_status} · review=
          {org.review_state}
        </p>
      )}
    </Card>
  );
}

export function VerificationTimeline({ events }: { events: VerificationEvent[] }) {
  return (
    <Card title="Verification history" testId="verification-history">
      {events.length === 0 ? (
        <p className="text-sm text-ink-soft" data-testid="verification-history-empty">
          No decisions yet. Submitted registrations wait in the admin verification queue.
        </p>
      ) : (
        <ol className="relative space-y-5 border-l border-line pl-5">
          {events.map((e) => (
            <li key={e.id} data-testid={`verification-event-${e.decision.toLowerCase()}`}>
              <span
                className="absolute -left-[5px] mt-1.5 h-2.5 w-2.5 rounded-full bg-ink"
                aria-hidden
              />
              <p className="text-sm font-semibold">{DECISION_LABEL[e.decision] ?? e.decision}</p>
              <p className="text-xs text-ink-soft">
                {e.actor_display_name} · {new Date(e.created_at).toLocaleString()}
              </p>
              {e.reason && (
                <p className="mt-1 rounded-lg bg-paper-deep px-3 py-2 text-sm">{e.reason}</p>
              )}
            </li>
          ))}
        </ol>
      )}
    </Card>
  );
}

export function MembersCard({ members }: { members: Member[] }) {
  return (
    <Card title="Members" testId="org-members">
      <ul className="divide-y divide-line/70">
        {members.map((m) => (
          <li
            key={m.id}
            className="flex flex-wrap items-center justify-between gap-2 py-2.5 text-sm"
          >
            <span>
              <span className="font-medium">{m.display_name}</span>{' '}
              <span className="text-ink-soft">{m.email}</span>
            </span>
            <span className="font-mono text-xs">
              {m.membership_role} · {m.status}
            </span>
          </li>
        ))}
      </ul>
    </Card>
  );
}

import { Link } from 'react-router-dom';
import { Badge } from '../../components/ui/Badge';
import { Card } from '../../components/ui/Surface';
import { useApiQuery } from '../../lib/useApi';
import { COORDINATION, type Connection } from './types';

/** Confirmed donor–NGO connections for the active organization (only exist after NGO acceptance). */
export function ConnectionsCard({ orgId }: { orgId: string }) {
  const q = useApiQuery<Connection[]>('/connections', orgId);
  if (!q.data?.length) return null;
  return (
    <Card title="Confirmed connections" testId="connections-card">
      <ul className="-mx-5 -my-4 divide-y divide-line/70">
        {q.data.map((c) => (
          <li key={c.id}>
            <Link
              to={`/connections/${c.id}`}
              className="flex items-center gap-3 px-5 py-3 text-sm hover:bg-paper-deep/50"
              data-testid={`connection-row-${c.id}`}
            >
              <span className="flex-1 font-semibold">
                {c.allocation.donation.reference} · {c.donor.display_name} →{' '}
                {c.recipient.display_name}
              </span>
              <Badge
                tone={c.coordination_status === 'HANDED_OVER' ? 'success' : 'pending'}
                label={COORDINATION[c.coordination_status]}
              />
            </Link>
          </li>
        ))}
      </ul>
    </Card>
  );
}

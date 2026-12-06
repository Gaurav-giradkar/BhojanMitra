import { ReservedItemsLine } from './ReservedItemsLine';
import { Link, useParams } from 'react-router-dom';
import { Badge } from '../../components/ui/Badge';
import { Button } from '../../components/ui/Button';
import { PageHeader } from '../../components/ui/PageHeader';
import { Card, ErrorState, Skeleton } from '../../components/ui/Surface';
import { useApiQuery } from '../../lib/useApi';
import { useAuth } from '../auth/authContext';
import { fmtDate, humanize } from '../donations/labels';
import { useActiveOrg } from '../organizations/ActiveOrgContext';
import { ErrorBanner } from './actions';
import { useAction } from './useAction';
import { COORDINATION, type Connection, type OrgContact } from './types';

function Contact({ title, o, testId }: { title: string; o: OrgContact; testId: string }) {
  const a = o.address;
  return (
    <Card title={title} testId={testId}>
      <dl className="space-y-1.5 text-sm">
        <p className="font-semibold">{o.display_name}</p>
        <p className="text-ink-soft">{o.legal_name}</p>
        <p>Phone: {o.phone ?? '—'}</p>
        <p>Email: {o.email ?? '—'}</p>
        <p>
          {[a.line1, a.line2, a.locality, a.city, a.region, a.postal_code, a.country_code]
            .filter(Boolean)
            .join(', ')}
        </p>
      </dl>
    </Card>
  );
}

const NEXT = {
  CONTACTS_SHARED: 'PICKUP_ARRANGED',
  PICKUP_ARRANGED: 'HANDED_OVER',
  HANDED_OVER: null,
} as const;

function Body({ c, orgId, reload }: { c: Connection; orgId?: string; reload: () => void }) {
  const act = useAction();
  const next = NEXT[c.coordination_status];
  const al = c.allocation;
  const p = c.pickup_address;
  return (
    <div className="space-y-6">
      <Card title="Coordination" testId="connection-coordination">
        <div className="flex flex-wrap items-center gap-3">
          <Badge
            tone={c.coordination_status === 'HANDED_OVER' ? 'success' : 'pending'}
            label={COORDINATION[c.coordination_status]}
            code={c.coordination_status}
            testId="connection-status"
          />
          {next && (
            <Button
              size="sm"
              loading={act.busy}
              onClick={() =>
                void act.run(
                  `/connections/${c.id}/coordination`,
                  { body: { coordination_status: next }, activeOrganizationId: orgId },
                  reload,
                )
              }
              data-testid="connection-advance-button"
            >
              Mark as {COORDINATION[next].toLowerCase()}
            </Button>
          )}
        </div>
        <div className="mt-3">
          <ErrorBanner err={act.err} />
        </div>
      </Card>
      <div className="grid gap-6 md:grid-cols-2">
        <Contact title="Donor contact" o={c.donor} testId="connection-donor-contact" />
        <Contact title="NGO contact" o={c.recipient} testId="connection-ngo-contact" />
      </div>
      <Card title="Donation and allocation" testId="connection-allocation">
        <div className="space-y-1.5 text-sm">
          <p className="font-semibold">
            {al.donation.reference} · {al.quantity_value.replace(/\.?0+$/, '')} {al.unit_code}{' '}
            allocated
          </p>
          {al.reserved_items.map((i) => (
            <p key={i.donation_item_id} className="text-ink-soft">
              {i.food_description} · {Number(i.quantity_value)} {i.unit_code} reserved · use by{' '}
              {fmtDate(i.declared_use_by_at)}
            </p>
          ))}
          {al.provenance_status === 'LEGACY_UNRESOLVED' && <ReservedItemsLine a={al} />}
          <p>
            Pickup window: {fmtDate(al.donation.available_from)} –{' '}
            {fmtDate(al.donation.available_until)}
          </p>
          <p>
            Pickup address:{' '}
            {[p.line1, p.line2, p.locality, p.city, p.region, p.postal_code]
              .filter(Boolean)
              .join(', ')}
          </p>
          {c.donor_notes && <p>Donor instructions: {c.donor_notes}</p>}
          {al.capacity_window && (
            <p>
              NGO receiving window: {fmtDate(al.capacity_window.starts_at)} –{' '}
              {fmtDate(al.capacity_window.ends_at)}
            </p>
          )}
        </div>
      </Card>
      <Card title="Decision history" testId="connection-history">
        <ol className="space-y-2 text-sm">
          {al.events.map((e, i) => (
            <li key={i} className="border-l-2 border-line pl-3">
              <span className="font-semibold">{humanize(e.event_type)}</span> ·{' '}
              {humanize(e.actor_type)} · {fmtDate(e.created_at)}
              {e.reason && <p>{e.reason}</p>}
            </li>
          ))}
        </ol>
      </Card>
    </div>
  );
}

export function ConnectionPage() {
  const { id } = useParams();
  const { me } = useAuth();
  const { active } = useActiveOrg();
  const orgId = me?.capabilities.admin && !active ? undefined : active?.organization_id;
  const q = useApiQuery<Connection>(`/connections/${id}`, orgId);
  return (
    <div className="mx-auto max-w-5xl" data-testid="connection-page">
      <PageHeader
        title="Donor–NGO connection"
        crumbs={[{ label: 'Home', to: '/home' }, { label: 'Connection' }]}
        description="Contact details are shared only between the two organizations and administrators."
        action={
          <Link to="/home">
            <Button variant="secondary">Back</Button>
          </Link>
        }
      />
      {q.loading && !q.data && <Skeleton rows={5} />}
      {q.error && <ErrorState error={q.error} onRetry={q.reload} />}
      {q.data && <Body c={q.data} orgId={orgId} reload={q.reload} />}
    </div>
  );
}

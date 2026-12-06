import { Pencil } from 'lucide-react';
import { Link, useParams, useSearchParams } from 'react-router-dom';
import { Button } from '../../components/ui/Button';
import { PageHeader } from '../../components/ui/PageHeader';
import { Banner, ErrorState, Skeleton } from '../../components/ui/Surface';
import { useApiQuery } from '../../lib/useApi';
import type { Member, Organization } from '../../types/api';
import { MembersCard, OrgDetailsCard, VerificationTimeline } from './OrgPanels';

/** State-specific guidance with the next permitted action (UI_UX §6.2, §13.2). */
function StatePanel({ org, canEdit }: { org: Organization; canEdit: boolean }) {
  const reason = org.latest_decision?.reason;
  const edit = canEdit && (
    <Link to={`/organizations/${org.id}/edit`}>
      <Button size="sm" icon={<Pencil size={14} />} data-testid="org-edit-button">
        Update details
      </Button>
    </Link>
  );
  switch (org.review_state) {
    case 'PENDING_VERIFICATION':
      return (
        <Banner tone="info" title="Submitted · pending verification" testId="org-state-panel">
          An administrator will review your registration. You'll get a notification when a decision
          is made.
        </Banner>
      );
    case 'INFORMATION_REQUESTED':
      return (
        <Banner
          tone="warning"
          title="More information requested"
          action={edit}
          testId="org-state-panel"
        >
          {reason && (
            <p
              className="mb-1 rounded-lg bg-white/60 px-3 py-2"
              data-testid="org-info-request-reason"
            >
              {reason}
            </p>
          )}
          <p>Update your details to respond.</p>
        </Banner>
      );
    case 'INFORMATION_PROVIDED':
      return (
        <Banner tone="info" title="Information provided · awaiting review" testId="org-state-panel">
          Your updates were sent to the reviewer.
        </Banner>
      );
    case 'VERIFIED_ACTIVE':
      return (
        <Banner tone="success" title="Verified and active" testId="org-state-panel">
          Your organization can use its {org.organization_type === 'DONOR' ? 'donor' : 'NGO'}{' '}
          workspace.
        </Banner>
      );
    case 'REJECTED':
      return (
        <Banner tone="danger" title="Registration rejected" testId="org-state-panel">
          {reason}
        </Banner>
      );
    case 'SUSPENDED':
      return (
        <Banner tone="danger" title="Organization suspended" testId="org-state-panel">
          {reason} Operational features are locked until reinstated.
        </Banner>
      );
    default:
      return null;
  }
}

export function OrganizationDetailPage() {
  const { id } = useParams();
  const [params] = useSearchParams();
  const q = useApiQuery<Organization>(`/organizations/${id}`);
  const canManage =
    !!q.data && (q.data.my_membership_role === 'OWNER' || q.data.my_membership_role === 'MANAGER');
  const members = useApiQuery<Member[]>(canManage ? `/organizations/${id}/members` : null);

  if (q.loading && !q.data) return <Skeleton rows={5} />;
  if (q.error) return <ErrorState error={q.error} onRetry={q.reload} />;
  const org = q.data!;
  return (
    <div data-testid="org-detail-page">
      <PageHeader
        title={org.display_name}
        crumbs={[{ label: 'Home', to: '/home' }, { label: org.display_name }]}
        action={
          canManage &&
          org.review_state !== 'INFORMATION_REQUESTED' && (
            <Link to={`/organizations/${org.id}/edit`}>
              <Button variant="secondary" icon={<Pencil size={16} />} data-testid="org-edit-button">
                Edit details
              </Button>
            </Link>
          )
        }
      />
      {params.get('registered') && (
        <div className="mb-4">
          <Banner tone="success" title="Registration submitted" testId="org-registered-banner">
            Your organization is now pending verification.
          </Banner>
        </div>
      )}
      <div className="mb-6">
        <StatePanel org={org} canEdit={canManage} />
      </div>
      <div className="grid gap-6 lg:grid-cols-[1fr_380px]">
        <OrgDetailsCard org={org} />
        <div className="space-y-6">
          <VerificationTimeline events={org.verification_history ?? []} />
          {members.data && <MembersCard members={members.data} />}
        </div>
      </div>
    </div>
  );
}

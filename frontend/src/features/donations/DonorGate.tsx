import { Fragment, type ReactNode } from 'react';
import { workspaceForOrgType } from '../../app/navigation';
import { isOperational, useActiveOrg } from '../organizations/ActiveOrgContext';
import { SwitchContext } from '../system/WorkspacePendingPage';

/** Renders donor pages only for a verified, active donor context; the API re-checks on every call. */
export function DonorGate({
  children,
}: {
  children: (orgId: string, orgName: string) => ReactNode;
}) {
  const { active } = useActiveOrg();
  if (!active || active.organization_type !== 'DONOR' || !isOperational(active))
    return (
      <div className="mx-auto max-w-3xl" data-testid="donor-context-required">
        <SwitchContext workspace={workspaceForOrgType('DONOR')} />
      </div>
    );
  return (
    <Fragment key={active.organization_id}>
      {children(active.organization_id, active.organization_display_name)}
    </Fragment>
  );
}

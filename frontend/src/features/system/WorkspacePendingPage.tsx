import type { Workspace } from '../../app/navigation';
import { Button } from '../../components/ui/Button';
import { isOperational, useActiveOrg } from '../organizations/ActiveOrgContext';

export function SwitchContext({ workspace }: { workspace: Workspace }) {
  const { memberships, setActiveId } = useActiveOrg();
  const eligible = memberships.filter(
    (m) => m.organization_type === workspace.orgType && isOperational(m),
  );
  return (
    <div
      className="mt-10 rounded-2xl border border-line bg-card px-6 py-6"
      data-testid="workspace-switch-context"
    >
      <p className="font-semibold">
        Your active organization is not a verified {workspace.label} organization
      </p>
      <p className="mt-1 text-sm text-ink-soft">
        Switch to one of your verified organizations to open this workspace.
      </p>
      <div className="mt-4 flex flex-wrap gap-2">
        {eligible.map((m) => (
          <Button
            key={m.organization_id}
            variant="secondary"
            onClick={() => setActiveId(m.organization_id)}
            data-testid={`workspace-switch-${m.organization_id}`}
          >
            Switch to {m.organization_display_name}
          </Button>
        ))}
      </div>
    </div>
  );
}

function ModuleList({ workspace }: { workspace: Workspace }) {
  return (
    <div
      className="rise mt-10 rounded-2xl border border-dashed border-line bg-card px-6 py-6"
      style={{ animationDelay: '120ms' }}
      data-testid={`workspace-modules-${workspace.id}`}
    >
      <p className="font-semibold">Access granted · modules not built yet</p>
      <p className="mt-1 text-sm text-ink-soft">
        The server confirmed your access to this workspace. These modules arrive in later
        milestones; none of them is simulated here.
      </p>
      <ul className="mt-4 grid gap-2 sm:grid-cols-2">
        {workspace.modules.map((m) => (
          <li
            key={m}
            className="flex flex-col items-start gap-1.5 rounded-lg border border-line/70 px-3 py-2 text-sm sm:flex-row sm:items-center sm:justify-between"
          >
            <span>{m}</span>
            <span className="shrink-0 whitespace-nowrap rounded-full bg-paper-deep px-2 py-0.5 text-[10px] font-semibold uppercase tracking-wider text-ink-soft">
              Not available yet
            </span>
          </li>
        ))}
      </ul>
    </div>
  );
}

export function WorkspacePendingPage({ workspace }: { workspace: Workspace }) {
  const { active } = useActiveOrg();
  const Icon = workspace.icon;
  const contextOk =
    !workspace.orgType ||
    (active?.organization_type === workspace.orgType && isOperational(active));
  return (
    <div className="mx-auto max-w-3xl" data-testid={`workspace-pending-${workspace.id}`}>
      <div className="rise flex h-14 w-14 items-center justify-center rounded-2xl bg-turmeric-soft text-[#7a520c]">
        <Icon size={26} aria-hidden />
      </div>
      <h1 className="rise mt-6 font-display text-4xl font-bold tracking-tight">
        {workspace.label} workspace
      </h1>
      {workspace.orgType && active && contextOk && (
        <p className="mt-2 text-sm text-ink-soft" data-testid="workspace-active-org">
          Acting as{' '}
          <span className="font-semibold text-ink">{active.organization_display_name}</span>
        </p>
      )}
      <p className="rise mt-3 text-lg text-ink-soft" style={{ animationDelay: '60ms' }}>
        {workspace.summary}
      </p>
      {contextOk ? <ModuleList workspace={workspace} /> : <SwitchContext workspace={workspace} />}
    </div>
  );
}

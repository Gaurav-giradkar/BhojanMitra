import { DemoBanner } from '../features/landing/LandingPage';
import {
  Activity,
  Bike,
  Building2,
  ClipboardCheck,
  HandHeart,
  Home,
  LogIn,
  LogOut,
  Menu,
  UserRound,
  X,
  type LucideIcon,
} from 'lucide-react';
import { useEffect, useState } from 'react';
import { Link, NavLink, Outlet, useLocation, useNavigate } from 'react-router-dom';
import { ORG_TYPE_LABEL } from '../components/ui/labels';
import { Banner } from '../components/ui/Surface';
import { useAuth } from '../features/auth/authContext';
import { NotificationBell } from '../features/notifications/NotificationBell';
import { isOperational, useActiveOrg } from '../features/organizations/ActiveOrgContext';
import type { MeData, MeMembership } from '../types/api';

interface NavItem {
  to: string;
  label: string;
  icon: LucideIcon;
  testId: string;
  locked?: boolean;
}

/** Only navigation relevant to the user's server-confirmed roles and the active organization (UI_UX §13.1). */
function navFor(
  me: MeData | null,
  active: MeMembership | null,
): { title: string; items: NavItem[] }[] {
  if (!me)
    return [
      {
        title: '',
        items: [
          { to: '/system', label: 'System status', icon: Activity, testId: 'nav-system-status' },
        ],
      },
    ];
  const work: NavItem[] = [];
  if (active) {
    const isDonor = active.organization_type === 'DONOR';
    work.push({
      to: isDonor ? '/donor' : '/ngo',
      label: isDonor ? 'Donor' : 'NGO',
      icon: isDonor ? HandHeart : Building2,
      testId: isDonor ? 'nav-workspace-donor' : 'nav-workspace-ngo',
      locked: !isOperational(active),
    });
  }
  if (me.volunteer_profile)
    work.push({
      to: '/volunteer',
      label: 'Volunteer',
      icon: Bike,
      testId: 'nav-workspace-volunteer',
      locked: !me.capabilities.volunteer,
    });
  const sections = [
    { title: '', items: [{ to: '/home', label: 'Home', icon: Home, testId: 'nav-home' }] },
  ];
  if (work.length) sections.push({ title: 'Workspace', items: work });
  if (me.capabilities.admin)
    sections.push({
      title: 'Admin',
      items: [
        { to: '/admin', label: 'Operations', icon: Activity, testId: 'nav-admin-operations' },
        {
          to: '/admin/eligibility',
          label: 'Eligibility reviews',
          icon: ClipboardCheck,
          testId: 'nav-admin-eligibility',
        },
        {
          to: '/admin/organizations',
          label: 'Verification queue',
          icon: ClipboardCheck,
          testId: 'nav-admin-verification',
        },
      ],
    });
  sections.push({
    title: 'System',
    items: [{ to: '/system', label: 'System status', icon: Activity, testId: 'nav-system-status' }],
  });
  return sections;
}

const linkClass = ({ isActive }: { isActive: boolean }) =>
  `flex min-h-10 items-center gap-3 rounded-lg px-3 py-2 text-sm transition-colors duration-150 ${isActive ? 'bg-turmeric text-night font-semibold' : 'text-paper/75 hover:bg-white/5 hover:text-paper'}`;

function Sidebar({ onNavigate }: { onNavigate?: () => void }) {
  const { me, status } = useAuth();
  const { active } = useActiveOrg();
  return (
    <nav aria-label="Primary" className="flex h-full flex-col gap-6 overflow-y-auto px-4 py-6">
      <Link
        to={me ? '/home' : '/system'}
        className="px-2"
        data-testid="app-wordmark"
        onClick={onNavigate}
      >
        <p className="font-display text-2xl font-bold tracking-tight text-paper">
          Bhojan<span className="text-turmeric">Mitra</span>
        </p>
        <p className="mt-0.5 text-xs text-paper/55">From surplus to verified delivery.</p>
      </Link>
      {navFor(me, active).map((s) => (
        <div key={s.title || 'main'}>
          {s.title && (
            <p className="mb-1.5 px-3 text-[11px] font-semibold uppercase tracking-[0.16em] text-paper/45">
              {s.title}
            </p>
          )}
          <div className="flex flex-col gap-0.5">
            {s.items.map(({ to, label, icon: Icon, testId, locked }) => (
              <NavLink
                key={to}
                to={to}
                end={to === '/admin'}
                className={linkClass}
                onClick={onNavigate}
                data-testid={testId}
              >
                <Icon size={18} aria-hidden /> {label}
                {locked !== undefined && (
                  <span className="ml-auto rounded-full border border-current/30 px-2 py-0.5 text-[10px] uppercase tracking-wider opacity-70">
                    {locked ? 'Locked' : 'Access'}
                  </span>
                )}
              </NavLink>
            ))}
          </div>
        </div>
      ))}
      {status !== 'signed_in' && (
        <NavLink
          to="/sign-in"
          onClick={onNavigate}
          className={(s) => `mt-auto ${linkClass(s)}`}
          data-testid="nav-sign-in"
        >
          <LogIn size={18} aria-hidden /> {status === 'loading' ? 'Checking session…' : 'Sign in'}
        </NavLink>
      )}
    </nav>
  );
}

function OrgSelector() {
  const { memberships, active, setActiveId } = useActiveOrg();
  const { pathname } = useLocation();
  const navigate = useNavigate();
  if (!active) return null;
  const typeLabel = (m: MeMembership) => ORG_TYPE_LABEL[m.organization_type];
  if (memberships.length === 1)
    return (
      <p className="truncate text-sm text-ink-soft" data-testid="active-org-label">
        Organization:{' '}
        <span className="font-semibold text-ink">{active.organization_display_name}</span> ·{' '}
        {typeLabel(active)}
      </p>
    );
  const onChange = (id: string) => {
    setActiveId(id);
    const next = memberships.find((m) => m.organization_id === id);
    if (next && (pathname.startsWith('/donor') || pathname.startsWith('/ngo')))
      navigate(next.organization_type === 'DONOR' ? '/donor' : '/ngo');
  };
  return (
    <label className="flex min-w-0 items-center gap-2 text-sm text-ink-soft">
      <span className="hidden sm:inline">Organization</span>
      <select
        value={active.organization_id}
        onChange={(e) => onChange(e.target.value)}
        data-testid="active-org-selector"
        className="w-full min-w-0 max-w-72 rounded-lg border border-line bg-white px-2 py-1.5 font-semibold text-ink"
      >
        {memberships.map((m) => (
          <option key={m.organization_id} value={m.organization_id}>
            {m.organization_display_name} · {typeLabel(m)}
          </option>
        ))}
      </select>
    </label>
  );
}

function UserMenu() {
  const { me, signOut } = useAuth();
  if (!me) return null;
  return (
    <div className="flex items-center gap-1">
      <Link
        to="/account"
        className="flex items-center gap-2 rounded-lg px-2 py-1.5 text-sm hover:bg-paper-deep"
        data-testid="nav-account"
      >
        <UserRound size={18} aria-hidden />{' '}
        <span className="hidden max-w-40 truncate md:inline">{me.user.display_name}</span>
      </Link>
      <button
        type="button"
        onClick={() => void signOut()}
        aria-label="Sign out"
        className="rounded-lg p-2 text-ink-soft hover:bg-paper-deep hover:text-ink"
        data-testid="shell-sign-out-button"
      >
        <LogOut size={18} />
      </button>
    </div>
  );
}

const ORG_BANNER: Record<string, { tone: 'warning' | 'danger'; title: string }> = {
  PENDING_VERIFICATION: { tone: 'warning', title: 'is pending verification' },
  INFORMATION_REQUESTED: { tone: 'warning', title: 'needs more information for verification' },
  INFORMATION_PROVIDED: { tone: 'warning', title: 'is awaiting re-review' },
  REJECTED: { tone: 'danger', title: 'was not approved' },
  SUSPENDED: { tone: 'danger', title: 'is suspended' },
};

function StatusBanner() {
  const { active } = useActiveOrg();
  const { pathname } = useLocation();
  if (!active || pathname.startsWith('/organizations/')) return null;
  const key =
    active.review_state ??
    (active.operational_status === 'SUSPENDED' ? 'SUSPENDED' : active.verification_status);
  const b = ORG_BANNER[key];
  if (!b) return null;
  return (
    <div className="mb-6">
      <Banner
        tone={b.tone}
        title={`${active.organization_display_name} ${b.title}`}
        testId="org-status-banner"
        action={
          <Link
            to={`/organizations/${active.organization_id}`}
            className="text-sm font-semibold underline"
          >
            View status
          </Link>
        }
      >
        Operational features stay locked until an administrator verifies the organization.
      </Banner>
    </div>
  );
}

export function AppShell() {
  const [open, setOpen] = useState(false);
  const { status } = useAuth();
  useEffect(() => {
    if (!open) return;
    const onKey = (e: KeyboardEvent) => e.key === 'Escape' && setOpen(false);
    window.addEventListener('keydown', onKey);
    return () => window.removeEventListener('keydown', onKey);
  }, [open]);
  return (
    <div className="min-h-screen lg:grid lg:grid-cols-[248px_1fr]">
      <aside className="sticky top-0 hidden h-screen bg-night lg:block">
        <Sidebar />
      </aside>
      {open && (
        <div className="fixed inset-0 z-40 lg:hidden" data-testid="mobile-nav-drawer">
          <div className="absolute inset-0 bg-night/50" onClick={() => setOpen(false)} />
          <div className="absolute inset-y-0 left-0 w-72 bg-night shadow-xl">
            <Sidebar onNavigate={() => setOpen(false)} />
          </div>
        </div>
      )}
      <div className="flex min-w-0 flex-col">
        <header className="sticky top-0 z-30 flex items-center gap-3 border-b border-line bg-paper/95 px-4 py-2.5 backdrop-blur sm:px-8">
          <button
            type="button"
            aria-label={open ? 'Close navigation' : 'Open navigation'}
            aria-expanded={open}
            onClick={() => setOpen((v) => !v)}
            className="rounded-lg p-2 hover:bg-paper-deep lg:hidden"
            data-testid="mobile-nav-toggle"
          >
            {open ? <X size={20} /> : <Menu size={20} />}
          </button>
          <div className="min-w-0 flex-1">
            <OrgSelector />
          </div>
          {status === 'signed_in' && <NotificationBell />}
          <UserMenu />
        </header>
        <main className="min-w-0 flex-1 px-4 py-6 sm:px-8 lg:px-12 lg:py-10">
          <div className="mx-auto max-w-6xl">
            <DemoBanner />
            <StatusBanner />
            <Outlet />
          </div>
        </main>
      </div>
    </div>
  );
}

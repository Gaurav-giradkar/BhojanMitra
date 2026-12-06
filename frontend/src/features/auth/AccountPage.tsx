import { useAuth } from './authContext';

function Row({ label, value, testId }: { label: string; value: string; testId: string }) {
  return (
    <div className="flex flex-col gap-1 border-b border-line/70 py-3 last:border-0 sm:flex-row sm:justify-between">
      <dt className="text-sm text-ink-soft">{label}</dt>
      <dd className="font-mono text-sm break-all" data-testid={testId}>
        {value}
      </dd>
    </div>
  );
}

/** Shows the verified identity and its PostgreSQL mapping exactly as returned by GET /me. */
export function AccountPage() {
  const { me, firebaseUser, signOut } = useAuth();
  if (!me) return null;
  const caps = Object.entries(me.capabilities)
    .map(([k, v]) => `${k}:${v ? 'yes' : 'no'}`)
    .join('  ');
  return (
    <div className="mx-auto max-w-3xl" data-testid="account-page">
      <p className="rise text-xs font-semibold uppercase tracking-[0.2em] text-turmeric">Account</p>
      <h1 className="rise mt-2 font-display text-4xl font-bold tracking-tight">
        {me.user.display_name}
      </h1>
      <section className="rise mt-8 rounded-2xl border border-line bg-card px-6 py-2">
        <dl>
          <Row label="Email" value={me.user.email ?? '—'} testId="account-email" />
          <Row
            label="Firebase UID"
            value={firebaseUser?.uid ?? '—'}
            testId="account-firebase-uid"
          />
          <Row label="BhojanMitra user ID" value={me.user.id} testId="account-user-id" />
          <Row label="Account status" value={me.user.status} testId="account-status" />
          <Row
            label="Organization memberships"
            value={String(me.memberships.length)}
            testId="account-memberships"
          />
          <Row
            label="Volunteer profile"
            value={me.volunteer_profile?.verification_status ?? 'none'}
            testId="account-volunteer"
          />
          <Row label="Capabilities (server)" value={caps} testId="account-capabilities" />
        </dl>
      </section>
      <button
        type="button"
        onClick={() => void signOut()}
        data-testid="account-sign-out-button"
        className="mt-6 rounded-full border border-ink/20 px-5 py-2.5 text-sm font-semibold hover:bg-paper-deep"
      >
        Sign out
      </button>
    </div>
  );
}

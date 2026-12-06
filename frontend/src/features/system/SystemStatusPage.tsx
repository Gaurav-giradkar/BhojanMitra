import { RefreshCw } from 'lucide-react';
import { StatusBadge } from '../../components/StatusBadge';
import { isFirebaseConfigured, missingFirebaseKeys } from '../../lib/firebase';
import type { CheckStatus, DependencyCheck } from '../../types/api';
import { useSystemStatus } from './useSystemStatus';

const CHECK_LABELS: Record<string, string> = {
  liveness: 'API liveness',
  firebase_client: 'Firebase client SDK configuration',
  database: 'PostgreSQL database',
  postgis: 'PostGIS extension',
  migrations: 'Database migrations',
  firebase_auth: 'Firebase token verification (API)',
};

function describe(check: DependencyCheck): string {
  if (check.version) return `Version ${check.version}`;
  if (check.revision) return `At revision ${check.revision}`;
  if (check.project_id) return `Project ${check.project_id}`;
  return check.detail ?? '';
}

function CheckRow({ name, status, detail }: { name: string; status: CheckStatus; detail: string }) {
  return (
    <li
      className="flex flex-col gap-2 border-b border-line/70 py-4 last:border-0 sm:flex-row sm:items-center"
      data-testid={`status-row-${name}`}
    >
      <div className="min-w-0 flex-1">
        <p className="font-medium">{CHECK_LABELS[name] ?? name}</p>
        {detail && <p className="mt-0.5 font-mono text-xs text-ink-soft">{detail}</p>}
      </div>
      <StatusBadge status={status} testId={`status-badge-${name}`} />
    </li>
  );
}

export function SystemStatusPage() {
  const { health, ready, error, loading, requestId, checkedAt, refresh } = useSystemStatus();
  const firebaseClient: CheckStatus = isFirebaseConfigured ? 'ok' : 'not_configured';

  return (
    <div className="mx-auto max-w-4xl">
      <header className="rise flex flex-col gap-6 sm:flex-row sm:items-end sm:justify-between">
        <div>
          <p className="text-xs font-semibold uppercase tracking-[0.2em] text-turmeric">
            Foundation
          </p>
          <h1 className="mt-2 font-display text-4xl font-bold tracking-tight sm:text-5xl">
            System status
          </h1>
          <p className="mt-3 max-w-xl text-ink-soft">
            Live checks from the BhojanMitra API. Nothing here is simulated — every row reflects the
            real dependency response.
          </p>
        </div>
        <button
          type="button"
          onClick={refresh}
          disabled={loading}
          data-testid="status-refresh-button"
          className="inline-flex items-center gap-2 self-start rounded-full bg-ink px-5 py-2.5 text-sm font-semibold text-paper transition-transform duration-200 hover:-translate-y-0.5 disabled:opacity-60"
        >
          <RefreshCw size={16} className={loading ? 'animate-spin' : ''} aria-hidden />
          {loading ? 'Checking…' : 'Re-check'}
        </button>
      </header>

      {error && (
        <div
          role="alert"
          data-testid="status-error"
          className="rise mt-8 rounded-xl border border-chili/30 bg-chili-soft px-5 py-4 text-chili"
        >
          <p className="font-semibold">API unreachable ({error.code})</p>
          <p className="mt-1 text-sm">{error.message}</p>
        </div>
      )}

      <section
        className="rise mt-10 rounded-2xl border border-line bg-card px-6 py-2 shadow-[0_1px_0_#d9cdb6]"
        style={{ animationDelay: '80ms' }}
        aria-busy={loading}
        data-testid="status-card-api"
      >
        <div className="flex items-center justify-between border-b border-line/70 py-4">
          <h2 className="font-display text-xl font-semibold">API</h2>
          {ready && (
            <span
              data-testid="status-overall"
              className={`rounded-md px-2.5 py-1 font-mono text-xs ${ready.status === 'ready' ? 'bg-leaf text-paper' : 'bg-ink text-paper'}`}
            >
              {ready.status === 'ready' ? 'READY' : 'NOT READY'}
            </span>
          )}
        </div>
        {loading && !ready && !error ? (
          <ul aria-label="Loading checks">
            {[0, 1, 2, 3, 4].map((i) => (
              <li key={i} className="my-4 h-8 animate-pulse rounded bg-paper-deep" />
            ))}
          </ul>
        ) : (
          <ul>
            <CheckRow
              name="liveness"
              status={health ? 'ok' : error ? 'error' : 'unknown'}
              detail={health ? `${health.service} v${health.version}` : ''}
            />
            {ready &&
              Object.entries(ready.checks).map(([name, check]) => (
                <CheckRow key={name} name={name} status={check.status} detail={describe(check)} />
              ))}
          </ul>
        )}
      </section>

      <section
        className="rise mt-6 rounded-2xl border border-line bg-card px-6 py-2"
        style={{ animationDelay: '160ms' }}
        data-testid="status-card-client"
      >
        <h2 className="border-b border-line/70 py-4 font-display text-xl font-semibold">
          Web client
        </h2>
        <ul>
          <CheckRow
            name="firebase_client"
            status={firebaseClient}
            detail={
              isFirebaseConfigured
                ? 'Client SDK config present'
                : `Missing ${missingFirebaseKeys().join(', ')}`
            }
          />
        </ul>
      </section>

      <p className="mt-6 font-mono text-xs text-ink-soft" data-testid="status-meta">
        {checkedAt ? `Checked ${checkedAt.toLocaleTimeString()}` : ''}
        {requestId ? ` · request ${requestId}` : ''}
        {ready ? ` · env ${ready.environment}` : ''}
      </p>
    </div>
  );
}

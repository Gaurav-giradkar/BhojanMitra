import { Bell } from 'lucide-react';
import { useEffect, useRef, useState } from 'react';
import { useNavigate } from 'react-router-dom';
import { apiRequest } from '../../lib/apiClient';
import { useApiQuery } from '../../lib/useApi';
import type { AppNotification } from '../../types/api';

const POLL_MS = 60_000;

export function NotificationBell() {
  const [open, setOpen] = useState(false);
  const q = useApiQuery<AppNotification[]>('/notifications?page_size=10');
  const navigate = useNavigate();
  const ref = useRef<HTMLDivElement>(null);
  const { reload } = q;

  useEffect(() => {
    const t = window.setInterval(reload, POLL_MS);
    return () => window.clearInterval(t);
  }, [reload]);

  useEffect(() => {
    if (!open) return;
    const onDown = (e: MouseEvent) => !ref.current?.contains(e.target as Node) && setOpen(false);
    const onKey = (e: KeyboardEvent) => e.key === 'Escape' && setOpen(false);
    document.addEventListener('mousedown', onDown);
    document.addEventListener('keydown', onKey);
    return () => {
      document.removeEventListener('mousedown', onDown);
      document.removeEventListener('keydown', onKey);
    };
  }, [open]);

  const unread = q.meta?.unread ?? 0;
  const openItem = async (n: AppNotification) => {
    if (!n.read_at)
      await apiRequest(`/notifications/${n.id}/read`, { method: 'POST' }).catch(() => undefined);
    setOpen(false);
    reload();
    if (n.resource_type === 'organization' && n.resource_id)
      navigate(`/organizations/${n.resource_id}`);
  };

  return (
    <div className="relative" ref={ref}>
      <button
        type="button"
        onClick={() => setOpen((v) => !v)}
        aria-label={`Notifications, ${unread} unread`}
        aria-expanded={open}
        className="relative rounded-lg p-2 text-ink-soft hover:bg-paper-deep hover:text-ink"
        data-testid="notifications-button"
      >
        <Bell size={20} />
        {unread > 0 && (
          <span
            className="absolute -right-0.5 -top-0.5 min-w-5 rounded-full bg-chili px-1 text-center text-[11px] font-bold leading-5 text-white"
            data-testid="notifications-unread-count"
          >
            {unread > 99 ? '99+' : unread}
          </span>
        )}
      </button>
      {open && (
        <div
          className="fixed inset-x-4 top-14 z-40 sm:absolute sm:inset-x-auto sm:right-0 sm:top-auto sm:mt-2 sm:w-[22rem] overflow-hidden rounded-xl border border-line bg-card shadow-lg"
          data-testid="notifications-panel"
        >
          <div className="flex items-center justify-between border-b border-line px-4 py-3">
            <p className="text-sm font-semibold">Notifications</p>
            {unread > 0 && (
              <button
                type="button"
                className="text-xs font-semibold underline"
                onClick={() =>
                  void apiRequest('/notifications/read-all', { method: 'POST' })
                    .catch(() => undefined)
                    .then(reload)
                }
                data-testid="notifications-mark-all-read"
              >
                Mark all read
              </button>
            )}
          </div>
          {q.error ? (
            <p className="px-4 py-6 text-sm text-chili">
              Could not load notifications ({q.error.code}).
            </p>
          ) : !q.data?.length ? (
            <p className="px-4 py-6 text-sm text-ink-soft" data-testid="notifications-empty">
              You're all caught up.
            </p>
          ) : (
            <ul className="max-h-96 overflow-y-auto">
              {q.data.map((n) => (
                <li key={n.id}>
                  <button
                    type="button"
                    onClick={() => void openItem(n)}
                    data-testid={`notification-item-${n.id}`}
                    className={`block w-full border-b border-line/60 px-4 py-3 text-left hover:bg-paper-deep ${n.read_at ? 'opacity-70' : ''}`}
                  >
                    <p className="flex items-center gap-2 text-sm font-semibold">
                      {!n.read_at && (
                        <span
                          className="h-2 w-2 shrink-0 rounded-full bg-chili"
                          aria-label="Unread"
                        />
                      )}
                      {n.title}
                    </p>
                    <p className="mt-0.5 line-clamp-2 text-xs text-ink-soft">{n.message}</p>
                    <p className="mt-1 font-mono text-[11px] text-ink-soft">
                      {new Date(n.created_at).toLocaleString()}
                    </p>
                  </button>
                </li>
              ))}
            </ul>
          )}
        </div>
      )}
    </div>
  );
}

import { createContext, useContext, useEffect, useMemo, useState, type ReactNode } from 'react';
import type { MeMembership } from '../../types/api';
import { useAuth } from '../auth/authContext';

interface ActiveOrgValue {
  memberships: MeMembership[];
  active: MeMembership | null;
  setActiveId: (id: string) => void;
}

const Ctx = createContext<ActiveOrgValue>({
  memberships: [],
  active: null,
  setActiveId: () => undefined,
});
const KEY = 'bm.activeOrganizationId';

/** Context selector limited to ACTIVE memberships the backend returned in /me (UI_UX §2). */
export function ActiveOrgProvider({ children }: { children: ReactNode }) {
  const { me } = useAuth();
  const memberships = useMemo(
    () => (me?.memberships ?? []).filter((m) => m.status === 'ACTIVE'),
    [me],
  );
  const storageKey = me ? `${KEY}.${me.user.id}` : null;
  const [selected, setSelected] = useState<string | null>(null);
  const stored = storageKey ? localStorage.getItem(storageKey) : null;
  const active =
    memberships.find((m) => m.organization_id === (selected ?? stored)) ?? memberships[0] ?? null;

  useEffect(() => {
    if (active && storageKey) localStorage.setItem(storageKey, active.organization_id);
  }, [active, storageKey]);

  const value = useMemo(
    () => ({ memberships, active, setActiveId: setSelected }),
    [memberships, active],
  );
  return <Ctx.Provider value={value}>{children}</Ctx.Provider>;
}

// eslint-disable-next-line react-refresh/only-export-components
export const useActiveOrg = () => useContext(Ctx);

/** Mirrors the backend rule: only VERIFIED + ACTIVE organizations grant operational access. */
// eslint-disable-next-line react-refresh/only-export-components
export const isOperational = (m: MeMembership) =>
  m.verification_status === 'VERIFIED' && m.operational_status === 'ACTIVE';

import { onAuthStateChanged, signOut as fbSignOut, type User } from 'firebase/auth';
import { useCallback, useEffect, useMemo, useState, type ReactNode } from 'react';
import { ApiError, apiRequest, setAuthTokenProvider } from '../../lib/apiClient';
import { getFirebaseAuth, isFirebaseConfigured, startAnalytics } from '../../lib/firebase';
import type { MeData } from '../../types/api';
import { AuthContext, type AuthState } from './authContext';
import { authErrorMessage, completeRedirect } from './googleAuth';

const INITIAL: AuthState = {
  status: isFirebaseConfigured ? 'loading' : 'unconfigured',
  firebaseUser: null,
  me: null,
  error: null,
};

async function loadMe(user: User): Promise<AuthState> {
  try {
    const res = await apiRequest<MeData>('/me');
    return { status: 'signed_in', firebaseUser: user, me: res.data, error: null };
  } catch (err) {
    const apiErr = err instanceof ApiError ? err : new ApiError(0, 'UNKNOWN', String(err));
    return { status: 'error', firebaseUser: user, me: null, error: apiErr };
  }
}

/** Firebase holds identity; the backend (/me) is the source of roles, memberships and capabilities. */
export function AuthProvider({ children }: { children: ReactNode }) {
  const [state, setState] = useState<AuthState>(INITIAL);

  useEffect(() => {
    if (!isFirebaseConfigured) return;
    const auth = getFirebaseAuth();
    setAuthTokenProvider(async () => (auth.currentUser ? auth.currentUser.getIdToken() : null));
    startAnalytics();
    completeRedirect(auth).catch((err: unknown) =>
      setState((s) => ({ ...s, redirectError: authErrorMessage(err) })),
    );
    const unsubscribe = onAuthStateChanged(auth, (user) => {
      if (!user) {
        setState((s) => ({
          status: 'signed_out',
          firebaseUser: null,
          me: null,
          error: null,
          redirectError: s.redirectError,
        }));
        return;
      }
      setState((s) => ({ ...s, status: 'loading' }));
      loadMe(user).then(setState);
    });
    return () => {
      unsubscribe();
      setAuthTokenProvider(null);
    };
  }, []);

  const signOut = useCallback(async () => {
    if (isFirebaseConfigured) await fbSignOut(getFirebaseAuth());
  }, []);

  const reloadMe = useCallback(async () => {
    const user = isFirebaseConfigured ? getFirebaseAuth().currentUser : null;
    if (user) setState(await loadMe(user));
  }, []);

  const value = useMemo(() => ({ ...state, signOut, reloadMe }), [state, signOut, reloadMe]);
  return <AuthContext.Provider value={value}>{children}</AuthContext.Provider>;
}

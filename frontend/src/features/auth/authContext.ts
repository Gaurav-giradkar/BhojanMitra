import { createContext, useContext } from 'react';
import type { User } from 'firebase/auth';
import type { ApiError } from '../../lib/apiClient';
import type { MeData } from '../../types/api';

export type AuthStatus = 'unconfigured' | 'loading' | 'signed_out' | 'signed_in' | 'error';

export interface AuthState {
  status: AuthStatus;
  firebaseUser: User | null;
  me: MeData | null;
  error: ApiError | null;
  redirectError?: string | null;
}

export interface AuthContextValue extends AuthState {
  signOut: () => Promise<void>;
  reloadMe: () => Promise<void>;
}

export const AuthContext = createContext<AuthContextValue | null>(null);

export function useAuth(): AuthContextValue {
  const ctx = useContext(AuthContext);
  if (!ctx) throw new Error('useAuth must be used inside <AuthProvider>');
  return ctx;
}

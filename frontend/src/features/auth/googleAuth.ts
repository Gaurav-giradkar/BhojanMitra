import {
  createUserWithEmailAndPassword,
  getRedirectResult,
  GoogleAuthProvider,
  signInWithEmailAndPassword,
  signInWithPopup,
  signInWithRedirect,
  type Auth,
} from 'firebase/auth';

const MESSAGES: Record<string, string> = {
  'auth/invalid-credential': 'Email or password is incorrect.',
  'auth/invalid-email': 'Enter a valid email address.',
  'auth/missing-password': 'Enter your password.',
  'auth/email-already-in-use': 'An account with this email already exists. Sign in instead.',
  'auth/weak-password': 'Password must be at least 6 characters.',
  'auth/operation-not-allowed': 'This sign-in method is not enabled in the Firebase project.',
  'auth/configuration-not-found': 'Firebase Authentication has not been set up for this project.',
  'auth/unauthorized-domain': `This domain (${typeof window !== 'undefined' ? window.location.hostname : ''}) is not in Firebase Authentication → Settings → Authorized domains.`,
  'auth/popup-closed-by-user': 'The Google window was closed before sign-in finished.',
  'auth/cancelled-popup-request': 'Another sign-in window was already open.',
  'auth/user-cancelled': 'Google sign-in was cancelled.',
  'auth/user-disabled': 'This account has been disabled.',
  'auth/account-exists-with-different-credential':
    'An account already exists with this email using a different sign-in method.',
  'auth/too-many-requests': 'Too many attempts. Try again later.',
  'auth/network-request-failed': 'Network error. Check your connection and try again.',
  'auth/internal-error':
    'Sign-in could not complete. If this page is embedded, open it in a new tab.',
  'auth/web-storage-unsupported':
    'This browser blocks the storage Firebase needs. Open the app in a normal tab.',
};

export function authErrorMessage(err: unknown): string | null {
  const code = (err as { code?: string })?.code ?? '';
  if (code === 'auth/popup-closed-by-user' || code === 'auth/cancelled-popup-request') return null;
  return MESSAGES[code] ?? `Sign-in failed (${code || 'unknown error'}).`;
}

const POPUP_FALLBACK = new Set([
  'auth/popup-blocked',
  'auth/operation-not-supported-in-this-environment',
]);

/** Popup first; falls back to full-page redirect only when the popup cannot be opened. */
export async function signInWithGoogle(auth: Auth): Promise<'popup' | 'redirect'> {
  const provider = new GoogleAuthProvider();
  provider.setCustomParameters({ prompt: 'select_account' });
  try {
    await signInWithPopup(auth, provider);
    return 'popup';
  } catch (err) {
    if (POPUP_FALLBACK.has((err as { code?: string }).code ?? '')) {
      await signInWithRedirect(auth, provider);
      return 'redirect';
    }
    throw err;
  }
}

export async function completeRedirect(auth: Auth): Promise<void> {
  await getRedirectResult(auth);
}

export const signInWithEmail = (auth: Auth, email: string, password: string) =>
  signInWithEmailAndPassword(auth, email, password);
export const createAccount = (auth: Auth, email: string, password: string) =>
  createUserWithEmailAndPassword(auth, email, password);

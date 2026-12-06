import { getAnalytics, isSupported } from 'firebase/analytics';
import { initializeApp, type FirebaseApp } from 'firebase/app';
import { browserLocalPersistence, getAuth, setPersistence, type Auth } from 'firebase/auth';
import { env } from './env';

// Required for Authentication; storage bucket, sender ID and measurement ID are optional.
const REQUIRED_KEYS = {
  apiKey: 'VITE_FIREBASE_API_KEY',
  authDomain: 'VITE_FIREBASE_AUTH_DOMAIN',
  projectId: 'VITE_FIREBASE_PROJECT_ID',
  appId: 'VITE_FIREBASE_APP_ID',
} as const;

export function missingFirebaseKeys(): string[] {
  return (Object.keys(REQUIRED_KEYS) as (keyof typeof REQUIRED_KEYS)[])
    .filter((k) => !env.firebase[k])
    .map((k) => REQUIRED_KEYS[k]);
}

export const isFirebaseConfigured = missingFirebaseKeys().length === 0;

/** `same-origin` serves the auth handler from this app's host via the /__/auth proxy. */
export function resolvedAuthDomain(): string {
  const d = env.firebase.authDomain;
  const sameOrigin = d === 'same-origin' || env.authSameOrigin;
  return sameOrigin && typeof window !== 'undefined' ? window.location.host : d;
}

export const isEmbeddedFrame = typeof window !== 'undefined' && window.self !== window.top;

let app: FirebaseApp | null = null;
let auth: Auth | null = null;

function firebaseApp(): FirebaseApp {
  if (!isFirebaseConfigured) {
    throw new Error(`Firebase is not configured: missing ${missingFirebaseKeys().join(', ')}`);
  }
  const { measurementId, storageBucket, messagingSenderId, ...required } = env.firebase;
  app ??= initializeApp({
    ...required,
    authDomain: resolvedAuthDomain(),
    ...(storageBucket && { storageBucket }),
    ...(messagingSenderId && { messagingSenderId }),
    ...(measurementId && { measurementId }),
  });
  return app;
}

export function getFirebaseAuth(): Auth {
  if (!auth) {
    auth = getAuth(firebaseApp());
    void setPersistence(auth, browserLocalPersistence);
  }
  return auth;
}

/** Optional, fire-and-forget. Never blocks or breaks authentication. */
export function startAnalytics(): void {
  if (!isFirebaseConfigured || !env.firebase.measurementId) return;
  isSupported()
    .then((ok) => {
      if (ok) getAnalytics(firebaseApp());
    })
    .catch(() => undefined);
}

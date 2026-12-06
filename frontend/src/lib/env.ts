const backendUrl = import.meta.env.REACT_APP_BACKEND_URL;
if (!backendUrl) {
  throw new Error('REACT_APP_BACKEND_URL is not set');
}

// Ingress routes /api on every host, so a different page origin uses its own host to avoid CORS.
function resolveApiOrigin(configured: string): string {
  const origin = configured.replace(/\/+$/, '');
  if (typeof window === 'undefined') return origin;
  const page = window.location.origin;
  const isLocal = /^https?:\/\/(localhost|127\.0\.0\.1)(:\d+)?$/.test(page);
  return page === origin || isLocal ? origin : page;
}

export const env = {
  apiBaseUrl: `${resolveApiOrigin(backendUrl)}/api/v1`,
  authSameOrigin: import.meta.env.VITE_FIREBASE_AUTH_SAME_ORIGIN === 'true',
  firebase: {
    apiKey: import.meta.env.VITE_FIREBASE_API_KEY ?? '',
    authDomain: import.meta.env.VITE_FIREBASE_AUTH_DOMAIN ?? '',
    projectId: import.meta.env.VITE_FIREBASE_PROJECT_ID ?? '',
    storageBucket: import.meta.env.VITE_FIREBASE_STORAGE_BUCKET ?? '',
    messagingSenderId: import.meta.env.VITE_FIREBASE_MESSAGING_SENDER_ID ?? '',
    appId: import.meta.env.VITE_FIREBASE_APP_ID ?? '',
    measurementId: import.meta.env.VITE_FIREBASE_MEASUREMENT_ID ?? '',
  },
} as const;

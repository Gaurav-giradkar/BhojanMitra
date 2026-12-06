/// <reference types="vitest/config" />
import tailwindcss from '@tailwindcss/vite';
import react from '@vitejs/plugin-react';
import { defineConfig, loadEnv } from 'vite';

export default defineConfig(({ mode }) => {
  const env = loadEnv(mode, process.cwd(), 'VITE_');
  const firebaseHost = env.VITE_FIREBASE_PROJECT_ID
    ? `https://${env.VITE_FIREBASE_PROJECT_ID}.firebaseapp.com`
    : undefined;
  // Same-origin Firebase auth handler (/__/auth/*) so popup/redirect sign-in survives
  // third-party storage partitioning. See firebase.google.com/docs/auth/web/redirect-best-practices.
  const proxy = firebaseHost
    ? {
        '/__/auth': { target: firebaseHost, changeOrigin: true, secure: true },
        '/__/firebase': { target: firebaseHost, changeOrigin: true, secure: true },
      }
    : undefined;
  return {
    plugins: [react(), tailwindcss()],
    envPrefix: ['VITE_', 'REACT_APP_'],
    server: { host: '0.0.0.0', port: 3000, strictPort: true, allowedHosts: true, proxy },
    preview: { host: '0.0.0.0', port: 3000, proxy },
    test: {
      environment: 'jsdom',
      setupFiles: ['./src/test/setup.ts'],
      env: { REACT_APP_BACKEND_URL: 'http://api.test' },
      css: false,
    },
  };
});

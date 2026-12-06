import { useRef, useState } from 'react';
import { ApiError, apiRequest, type RequestOptions } from '../../lib/apiClient';

export const toErr = (x: unknown) =>
  x instanceof ApiError ? x : new ApiError(0, 'UNKNOWN', String(x));

/** Runs one write at a time; the server remains the source of truth. */
export function useAction() {
  const [busy, setBusy] = useState(false);
  const [err, setErr] = useState<ApiError | null>(null);
  const inFlight = useRef(false);
  const run = async (path: string, opts: RequestOptions, onDone?: () => void) => {
    if (inFlight.current) return false;
    inFlight.current = true;
    setBusy(true);
    setErr(null);
    try {
      await apiRequest(path, { method: 'POST', ...opts });
      onDone?.();
      return true;
    } catch (x) {
      setErr(toErr(x));
      return false;
    } finally {
      inFlight.current = false;
      setBusy(false);
    }
  };
  return { busy, err, run, setErr };
}

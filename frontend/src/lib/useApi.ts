import { useCallback, useEffect, useState } from 'react';
import { ApiError, apiRequest } from './apiClient';
import type { ApiMeta } from '../types/api';

export interface QueryState<T> {
  data: T | null;
  meta: ApiMeta | null;
  error: ApiError | null;
  loading: boolean;
  reload: () => void;
}

/** Minimal GET hook: real API data only; `path=null` skips the request. */
export function useApiQuery<T>(path: string | null, activeOrganizationId?: string): QueryState<T> {
  const [state, setState] = useState<Omit<QueryState<T>, 'reload'>>({
    data: null,
    meta: null,
    error: null,
    loading: !!path,
  });
  const [tick, setTick] = useState(0);

  useEffect(() => {
    if (!path) return;
    const controller = new AbortController();
    apiRequest<T>(path, { signal: controller.signal, activeOrganizationId }).then(
      (res) => setState({ data: res.data, meta: res.meta, error: null, loading: false }),
      (err: unknown) => {
        if ((err as Error)?.name === 'AbortError') return;
        setState({
          data: null,
          meta: null,
          loading: false,
          error: err instanceof ApiError ? err : new ApiError(0, 'UNKNOWN', String(err)),
        });
      },
    );
    return () => controller.abort();
  }, [path, activeOrganizationId, tick]);

  const reload = useCallback(() => {
    setState((s) => ({ ...s, loading: true }));
    setTick((t) => t + 1);
  }, []);

  return { ...state, reload };
}

export function newIdempotencyKey(): string {
  return crypto.randomUUID();
}

export function fieldErrors(err: unknown): Record<string, string> {
  if (!(err instanceof ApiError)) return {};
  return Object.fromEntries(
    err.details.filter((d) => d.field).map((d) => [d.field as string, d.reason]),
  );
}

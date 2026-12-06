import { useCallback, useEffect, useRef, useState } from 'react';
import { ApiError, apiRequest } from '../../lib/apiClient';
import type { HealthData, ReadyData } from '../../types/api';

export interface SystemStatus {
  health: HealthData | null;
  ready: ReadyData | null;
  requestId: string | null;
  error: ApiError | null;
  loading: boolean;
  checkedAt: Date | null;
}

const INITIAL: SystemStatus = {
  health: null,
  ready: null,
  requestId: null,
  error: null,
  loading: true,
  checkedAt: null,
};

async function fetchStatus(signal?: AbortSignal): Promise<SystemStatus> {
  try {
    const [health, ready] = await Promise.all([
      apiRequest<HealthData>('/health', { signal }),
      apiRequest<ReadyData>('/ready', { signal, acceptStatuses: [503] }),
    ]);
    return {
      health: health.data,
      ready: ready.data,
      requestId: ready.meta.request_id,
      error: null,
      loading: false,
      checkedAt: new Date(),
    };
  } catch (err) {
    if ((err as Error)?.name === 'AbortError') throw err;
    const apiErr = err instanceof ApiError ? err : new ApiError(0, 'UNKNOWN', String(err));
    return { ...INITIAL, loading: false, error: apiErr, checkedAt: new Date() };
  }
}

export function useSystemStatus() {
  const [state, setState] = useState<SystemStatus>(INITIAL);
  const inFlight = useRef<AbortController | null>(null);

  useEffect(() => {
    const controller = new AbortController();
    fetchStatus(controller.signal).then(setState, () => undefined);
    return () => {
      controller.abort();
      inFlight.current?.abort();
    };
  }, []);

  const refresh = useCallback(() => {
    inFlight.current?.abort();
    const controller = new AbortController();
    inFlight.current = controller;
    setState((s) => ({ ...s, loading: true, error: null }));
    fetchStatus(controller.signal).then(setState, () => undefined);
  }, []);

  return { ...state, refresh };
}

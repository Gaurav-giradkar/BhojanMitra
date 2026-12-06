import type { ApiEnvelope, ApiErrorBody, ApiErrorDetail } from '../types/api';
import { env } from './env';

export class ApiError extends Error {
  constructor(
    readonly status: number,
    readonly code: string,
    message: string,
    readonly details: ApiErrorDetail[] = [],
    readonly requestId?: string,
  ) {
    super(message);
    this.name = 'ApiError';
  }
}

type TokenProvider = () => Promise<string | null>;
let tokenProvider: TokenProvider | null = null;

/** Registered by the auth layer (next milestone) to attach Firebase ID tokens. */
export function setAuthTokenProvider(provider: TokenProvider | null): void {
  tokenProvider = provider;
}

export interface RequestOptions {
  method?: 'GET' | 'POST' | 'PUT' | 'PATCH' | 'DELETE';
  body?: unknown;
  idempotencyKey?: string;
  activeOrganizationId?: string;
  /** Non-2xx statuses whose body is still a data envelope (e.g. 503 from /ready). */
  acceptStatuses?: number[];
  signal?: AbortSignal;
}

export interface ApiResult<T> extends ApiEnvelope<T> {
  status: number;
}

async function baseHeaders(activeOrganizationId?: string): Promise<Record<string, string>> {
  const headers: Record<string, string> = {};
  if (activeOrganizationId) headers['X-Active-Organization-Id'] = activeOrganizationId;
  const token = tokenProvider ? await tokenProvider() : null;
  if (token) headers.Authorization = `Bearer ${token}`;
  return headers;
}

/** Authenticated binary GET (e.g. private donation photos). */
export async function apiBlob(path: string, activeOrganizationId?: string): Promise<Blob> {
  const response = await fetch(`${env.apiBaseUrl}${path}`, {
    headers: await baseHeaders(activeOrganizationId),
  }).catch(() => {
    throw new ApiError(0, 'NETWORK_ERROR', 'Could not reach the BhojanMitra API.');
  });
  if (!response.ok) throw new ApiError(response.status, 'FILE_UNAVAILABLE', 'File unavailable.');
  return response.blob();
}

export async function apiRequest<T>(
  path: string,
  options: RequestOptions = {},
): Promise<ApiResult<T>> {
  const isForm = typeof FormData !== 'undefined' && options.body instanceof FormData;
  const headers: Record<string, string> = {
    Accept: 'application/json',
    ...(await baseHeaders(options.activeOrganizationId)),
  };
  if (options.body !== undefined && !isForm) headers['Content-Type'] = 'application/json';
  if (options.idempotencyKey) headers['Idempotency-Key'] = options.idempotencyKey;

  let response: Response;
  try {
    response = await fetch(`${env.apiBaseUrl}${path}`, {
      method: options.method ?? 'GET',
      headers,
      body:
        options.body === undefined
          ? undefined
          : isForm
            ? (options.body as FormData)
            : JSON.stringify(options.body),
      signal: options.signal,
    });
  } catch (cause) {
    if ((cause as Error)?.name === 'AbortError') throw cause;
    throw new ApiError(0, 'NETWORK_ERROR', 'Could not reach the BhojanMitra API.');
  }

  const payload: unknown = await response.json().catch(() => null);
  const requestId = response.headers.get('X-Request-Id') ?? undefined;

  if (response.ok || options.acceptStatuses?.includes(response.status)) {
    if (payload && typeof payload === 'object' && 'data' in payload) {
      return { ...(payload as ApiEnvelope<T>), status: response.status };
    }
  }
  const err = (payload as ApiErrorBody | null)?.error;
  throw new ApiError(
    response.status,
    err?.code ?? 'UNEXPECTED_RESPONSE',
    err?.message ?? 'The server returned an unexpected response.',
    err?.details ?? [],
    requestId,
  );
}

import { describe, expect, it, vi } from 'vitest';
import { ApiError, apiRequest, setAuthTokenProvider } from './apiClient';

function jsonResponse(body: unknown, status = 200) {
  return new Response(JSON.stringify(body), {
    status,
    headers: { 'Content-Type': 'application/json', 'X-Request-Id': 'rid-1' },
  });
}

describe('apiRequest', () => {
  it('calls the versioned API base and returns the envelope', async () => {
    const fetchSpy = vi
      .spyOn(globalThis, 'fetch')
      .mockResolvedValue(jsonResponse({ data: { status: 'ok' }, meta: { request_id: 'r' } }));
    const res = await apiRequest<{ status: string }>('/health');
    expect(fetchSpy.mock.calls[0]?.[0]).toBe('http://api.test/api/v1/health');
    expect(res.data.status).toBe('ok');
    expect(res.status).toBe(200);
  });

  it('raises ApiError with the server error code', async () => {
    vi.spyOn(globalThis, 'fetch').mockResolvedValue(
      jsonResponse(
        {
          error: { code: 'STATE_CONFLICT', message: 'Refresh', details: [] },
          meta: { request_id: 'r' },
        },
        409,
      ),
    );
    await expect(apiRequest('/x')).rejects.toMatchObject({
      status: 409,
      code: 'STATE_CONFLICT',
      requestId: 'rid-1',
    });
  });

  it('returns accepted non-2xx data envelopes (readiness 503)', async () => {
    vi.spyOn(globalThis, 'fetch').mockResolvedValue(
      jsonResponse({ data: { status: 'not_ready' }, meta: { request_id: 'r' } }, 503),
    );
    const res = await apiRequest<{ status: string }>('/ready', { acceptStatuses: [503] });
    expect(res.status).toBe(503);
    expect(res.data.status).toBe('not_ready');
  });

  it('maps network failures to NETWORK_ERROR', async () => {
    vi.spyOn(globalThis, 'fetch').mockRejectedValue(new TypeError('Failed to fetch'));
    const err = await apiRequest('/health').catch((e: unknown) => e);
    expect(err).toBeInstanceOf(ApiError);
    expect((err as ApiError).code).toBe('NETWORK_ERROR');
  });

  it('attaches bearer token, idempotency key and organization context headers', async () => {
    const fetchSpy = vi
      .spyOn(globalThis, 'fetch')
      .mockResolvedValue(jsonResponse({ data: {}, meta: { request_id: 'r' } }, 201));
    setAuthTokenProvider(async () => 'token-123');
    await apiRequest('/x', {
      method: 'POST',
      body: { a: 1 },
      idempotencyKey: 'idem-1',
      activeOrganizationId: 'org-1',
    });
    setAuthTokenProvider(null);
    const headers = fetchSpy.mock.calls[0]?.[1]?.headers as Record<string, string>;
    expect(headers.Authorization).toBe('Bearer token-123');
    expect(headers['Idempotency-Key']).toBe('idem-1');
    expect(headers['X-Active-Organization-Id']).toBe('org-1');
  });
});

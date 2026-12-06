import { fireEvent, render, screen, waitFor } from '@testing-library/react';
import { MemoryRouter, Route, Routes } from 'react-router-dom';
import { describe, expect, it, vi } from 'vitest';
import { emptyForm, emptyItem } from './donationForm';
import { DonationEditor } from './DonationFormPage';

const REF: Record<string, unknown> = {
  '/reference/food-categories': [
    { code: 'PREPARED_MEAL', display_name: 'Prepared meals', description: null, is_active: true },
  ],
  '/reference/measurement-units': [
    {
      code: 'PORTION',
      display_name: 'Portion',
      dimension: 'COUNT',
      decimal_places: 0,
      is_active: true,
    },
  ],
  '/eligibility-policy/active': null,
};

const json = (data: unknown, status = 200) =>
  new Response(JSON.stringify(status < 400 ? { data, meta: { request_id: 'r' } } : data), {
    status,
    headers: { 'Content-Type': 'application/json' },
  });

function setup(submitStatus = 200) {
  const calls: { url: string; method: string; headers: Record<string, string> }[] = [];
  let release: () => void = () => undefined;
  const gate = new Promise<void>((r) => (release = r));
  vi.spyOn(globalThis, 'fetch').mockImplementation(async (input, init) => {
    const url = String(input).replace('http://api.test/api/v1', '');
    const method = init?.method ?? 'GET';
    calls.push({ url, method, headers: (init?.headers ?? {}) as Record<string, string> });
    if (method === 'GET') return json(REF[url]);
    if (url === '/donations') {
      await gate;
      return json({ id: 'd1', status: 'DRAFT' }, 201);
    }
    if (submitStatus >= 400)
      return json(
        { error: { code: 'VALIDATION_ERROR', message: 'Bad window', details: [] }, meta: {} },
        submitStatus,
      );
    return json({ id: 'd1', status: 'PENDING_ELIGIBILITY' });
  });
  const initial = emptyForm(
    {
      line1: 'A',
      line2: null,
      locality: null,
      city: 'B',
      region: 'C',
      postal_code: null,
      country_code: 'IN',
    },
    null,
    new Date(Date.now() - 60_000),
  );
  initial.items = [
    {
      ...emptyItem(),
      food_category_code: 'PREPARED_MEAL',
      food_description: 'Rice',
      quantity_value: '5',
      unit_code: 'PORTION',
    },
  ];
  render(
    <MemoryRouter initialEntries={['/new']}>
      <Routes>
        <Route path="/new" element={<DonationEditor orgId="org-1" initial={initial} />} />
        <Route path="/donor/donations/:id" element={<p data-testid="detail-route">detail</p>} />
      </Routes>
    </MemoryRouter>,
  );
  return { calls, release };
}

describe('DonationEditor', () => {
  it('creates once and submits once even when clicked repeatedly', async () => {
    const { calls, release } = setup();
    const btn = await screen.findByTestId('submit-donation-button');
    fireEvent.click(btn);
    fireEvent.click(btn);
    fireEvent.click(screen.getByTestId('save-draft-button'));
    release();
    await screen.findByTestId('detail-route');
    const writes = calls.filter((c) => c.method !== 'GET');
    expect(writes.map((c) => `${c.method} ${c.url}`)).toEqual([
      'POST /donations',
      'POST /donations/d1/submit',
    ]);
    expect(writes.every((c) => c.headers['Idempotency-Key'])).toBe(true);
    expect(writes.every((c) => c.headers['X-Active-Organization-Id'] === 'org-1')).toBe(true);
  });

  it('keeps the saved draft and shows the server error when submission fails', async () => {
    const { calls, release } = setup(422);
    release();
    fireEvent.click(await screen.findByTestId('submit-donation-button'));
    expect(await screen.findByTestId('donation-form-error')).toHaveTextContent(
      'Draft saved, but it was not submitted',
    );
    fireEvent.click(screen.getByTestId('save-draft-button'));
    await waitFor(() =>
      expect(calls.some((c) => c.method === 'PATCH' && c.url === '/donations/d1')).toBe(true),
    );
    expect(calls.filter((c) => c.method === 'POST' && c.url === '/donations')).toHaveLength(1);
  });

  it('does not call the API when required fields are missing', async () => {
    const { calls } = setup();
    fireEvent.change(await screen.findByTestId('item-0-food-description-input'), {
      target: { value: '' },
    });
    fireEvent.click(screen.getByTestId('save-draft-button'));
    expect(await screen.findByTestId('donation-form-invalid')).toBeInTheDocument();
    expect(calls.filter((c) => c.method !== 'GET')).toHaveLength(0);
  });
});

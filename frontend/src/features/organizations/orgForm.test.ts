import { describe, expect, it } from 'vitest';
import { EMPTY_FORM, serverFieldErrors, toPayload, validate } from './orgForm';

const filled = {
  ...EMPTY_FORM,
  organization_type: 'DONOR' as const,
  legal_name: ' Legal Co ',
  display_name: 'Kitchen',
  line1: 'Road 1',
  city: 'Pune',
  region: 'MH',
  country_code: 'in',
};

describe('organization form', () => {
  it('requires a type, names and address fields', () => {
    expect(validate('type', EMPTY_FORM).organization_type).toBeTruthy();
    expect(Object.keys(validate('details', EMPTY_FORM))).toEqual(['legal_name', 'display_name']);
    expect(validate('address', { ...filled, line1: '' }).line1).toBeTruthy();
  });

  it('rejects half-entered or out-of-range coordinates', () => {
    expect(validate('address', { ...filled, latitude: '19' }).latitude).toBeTruthy();
    expect(
      validate('address', { ...filled, latitude: '95', longitude: '73' }).latitude,
    ).toBeTruthy();
    expect(validate('address', { ...filled, latitude: '19.1', longitude: '73.2' })).toEqual({});
  });

  it('builds the documented request without status fields', () => {
    const body = toPayload({ ...filled, latitude: '19.1', longitude: '73.2' }, true);
    expect(body).toMatchObject({
      organization_type: 'DONOR',
      legal_name: 'Legal Co',
      email: null,
      location: { latitude: 19.1, longitude: 73.2 },
    });
    expect(body.address.country_code).toBe('IN');
    expect(body).not.toHaveProperty('verification_status');
    expect(toPayload(filled, false)).not.toHaveProperty('organization_type');
  });

  it('maps nested server field errors to form keys', () => {
    expect(serverFieldErrors({ 'address.city': 'required' })).toEqual({ city: 'required' });
  });
});

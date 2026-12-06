import { describe, expect, it } from 'vitest';
import {
  emptyForm,
  emptyItem,
  formFromDetail,
  fromLocalInput,
  toPayload,
  validate,
} from './donationForm';
import type { DonationDetail, MeasurementUnit } from './types';

const UNITS: MeasurementUnit[] = [
  {
    code: 'PORTION',
    display_name: 'Portion',
    dimension: 'COUNT',
    decimal_places: 0,
    is_active: true,
  },
  { code: 'KG', display_name: 'Kilogram', dimension: 'MASS', decimal_places: 3, is_active: true },
];
const ADDRESS = {
  line1: '1 Test Road',
  line2: null,
  locality: null,
  city: 'Pune',
  region: 'MH',
  postal_code: null,
  country_code: 'IN',
};

function filled() {
  const f = emptyForm(ADDRESS, null, new Date('2030-01-01T10:00:00Z'));
  f.items = [
    {
      ...emptyItem(),
      food_category_code: 'PREPARED_MEAL',
      food_description: 'Rice',
      quantity_value: '10',
      unit_code: 'PORTION',
    },
    {
      ...emptyItem(),
      food_category_code: 'BAKERY',
      food_description: 'Bread',
      quantity_value: '2.5',
      unit_code: 'KG',
    },
  ];
  return f;
}

describe('donation form', () => {
  it('builds a timezone-aware payload with multiple items and no status', () => {
    const p = toPayload(filled());
    expect(p.items).toHaveLength(2);
    expect(p.available_from).toMatch(/Z$/);
    expect(p.pickup_address.line2).toBeNull();
    expect(p.pickup_location).toBeNull();
    expect(p).not.toHaveProperty('status');
    expect(fromLocalInput('')).toBeNull();
  });

  it('passes a complete form', () => {
    expect(validate(filled(), UNITS, 'draft', new Date('2030-01-01T09:00:00Z').getTime())).toEqual(
      {},
    );
  });

  it('flags quantity, unit precision, window and use-by problems with API field paths', () => {
    const f = filled();
    f.items[0]!.quantity_value = '1.5';
    f.items[1]!.quantity_value = '0';
    f.items[1]!.prepared_at = '2030-01-01T12:00';
    f.items[1]!.declared_use_by_at = '2030-01-01T11:00';
    f.available_until = f.available_from;
    const e = validate(f, UNITS, 'draft');
    expect(e['items.0.quantity_value']).toMatch(/decimal places/);
    expect(e['items.1.quantity_value']).toBeDefined();
    expect(e['items.1.declared_use_by_at']).toBeDefined();
    expect(e['available_until']).toBeDefined();
  });

  it('only blocks past windows when submitting', () => {
    const f = filled();
    const later = new Date('2031-01-01T00:00:00Z').getTime();
    expect(validate(f, UNITS, 'draft', later)['available_until']).toBeUndefined();
    expect(validate(f, UNITS, 'submit', later)['available_until']).toMatch(/ended/);
  });

  it('round-trips a saved draft', () => {
    const d = {
      pickup_address: ADDRESS,
      pickup_location: { latitude: 18.5, longitude: 73.8 },
      available_from: '2030-01-01T10:00:00+00:00',
      available_until: '2030-01-01T13:00:00+00:00',
      donor_notes: 'Gate 2',
      declaration_codes: ['D1'],
      items: [
        {
          id: 'i1',
          food_category_code: 'BAKERY',
          food_description: 'Bread',
          quantity_value: '2.500',
          unit_code: 'KG',
          prepared_at: null,
          declared_use_by_at: null,
          handling_notes: null,
        },
      ],
    } as unknown as DonationDetail;
    const p = toPayload(formFromDetail(d));
    expect(p.items[0]!.quantity_value).toBe('2.5');
    expect(p.pickup_location).toEqual({ latitude: 18.5, longitude: 73.8 });
    expect(p.available_until).toBe('2030-01-01T13:00:00.000Z');
    expect(p.declaration_codes).toEqual(['D1']);
  });
});

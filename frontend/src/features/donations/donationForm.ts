import type { OrgAddress } from '../../types/api';
import type { DonationDetail, MeasurementUnit } from './types';

export interface ItemForm {
  key: string;
  food_category_code: string;
  food_description: string;
  quantity_value: string;
  unit_code: string;
  prepared_at: string;
  declared_use_by_at: string;
  handling_notes: string;
}

export interface DonationForm {
  address: Record<keyof OrgAddress, string>;
  latitude: string;
  longitude: string;
  available_from: string;
  available_until: string;
  donor_notes: string;
  declaration_codes: string[];
  items: ItemForm[];
}

export type FormErrors = Record<string, string>;

const pad = (n: number) => String(n).padStart(2, '0');

/** ISO timestamp -> value for <input type="datetime-local"> in the browser's timezone. */
export function toLocalInput(iso: string | null | undefined): string {
  if (!iso) return '';
  const d = new Date(iso);
  return `${d.getFullYear()}-${pad(d.getMonth() + 1)}-${pad(d.getDate())}T${pad(d.getHours())}:${pad(d.getMinutes())}`;
}

/** datetime-local value -> timezone-aware ISO string (the API rejects naive times). */
export function fromLocalInput(v: string): string | null {
  if (!v) return null;
  const d = new Date(v);
  return Number.isNaN(d.getTime()) ? null : d.toISOString();
}

let seq = 0;
export const emptyItem = (): ItemForm => ({
  key: `item-${++seq}`,
  food_category_code: '',
  food_description: '',
  quantity_value: '',
  unit_code: '',
  prepared_at: '',
  declared_use_by_at: '',
  handling_notes: '',
});

const addr = (a?: OrgAddress | null): DonationForm['address'] => ({
  line1: a?.line1 ?? '',
  line2: a?.line2 ?? '',
  locality: a?.locality ?? '',
  city: a?.city ?? '',
  region: a?.region ?? '',
  postal_code: a?.postal_code ?? '',
  country_code: a?.country_code ?? 'IN',
});

export function emptyForm(
  address?: OrgAddress | null,
  location?: { latitude: number; longitude: number } | null,
  now = new Date(),
): DonationForm {
  return {
    address: addr(address),
    latitude: location ? String(location.latitude) : '',
    longitude: location ? String(location.longitude) : '',
    available_from: toLocalInput(now.toISOString()),
    available_until: toLocalInput(new Date(now.getTime() + 3 * 3600_000).toISOString()),
    donor_notes: '',
    declaration_codes: [],
    items: [emptyItem()],
  };
}

export function formFromDetail(d: DonationDetail): DonationForm {
  return {
    address: addr(d.pickup_address),
    latitude: d.pickup_location ? String(d.pickup_location.latitude) : '',
    longitude: d.pickup_location ? String(d.pickup_location.longitude) : '',
    available_from: toLocalInput(d.available_from),
    available_until: toLocalInput(d.available_until),
    donor_notes: d.donor_notes ?? '',
    declaration_codes: [...d.declaration_codes],
    items: d.items.map((it) => ({
      ...emptyItem(),
      food_category_code: it.food_category_code,
      food_description: it.food_description,
      quantity_value: String(Number(it.quantity_value)),
      unit_code: it.unit_code,
      prepared_at: toLocalInput(it.prepared_at),
      declared_use_by_at: toLocalInput(it.declared_use_by_at),
      handling_notes: it.handling_notes ?? '',
    })),
  };
}

const orNull = (v: string) => (v.trim() ? v.trim() : null);

export function toPayload(f: DonationForm) {
  const a = f.address;
  const hasLoc = f.latitude.trim() !== '' && f.longitude.trim() !== '';
  return {
    pickup_address: {
      line1: a.line1.trim(),
      line2: orNull(a.line2),
      locality: orNull(a.locality),
      city: a.city.trim(),
      region: a.region.trim(),
      postal_code: orNull(a.postal_code),
      country_code: a.country_code.trim().toUpperCase(),
    },
    pickup_location: hasLoc
      ? { latitude: Number(f.latitude), longitude: Number(f.longitude) }
      : null,
    available_from: fromLocalInput(f.available_from),
    available_until: fromLocalInput(f.available_until),
    items: f.items.map((it) => ({
      food_category_code: it.food_category_code,
      food_description: it.food_description.trim(),
      quantity_value: it.quantity_value.trim(),
      unit_code: it.unit_code,
      prepared_at: fromLocalInput(it.prepared_at),
      declared_use_by_at: fromLocalInput(it.declared_use_by_at),
      handling_notes: orNull(it.handling_notes),
    })),
    donor_notes: orNull(f.donor_notes),
    declaration_codes: f.declaration_codes,
  };
}

function validateItem(
  it: ItemForm,
  i: number,
  units: MeasurementUnit[],
  submit: boolean,
  now: number,
): FormErrors {
  const e: FormErrors = {};
  const p = `items.${i}`;
  if (!it.food_category_code) e[`${p}.food_category_code`] = 'Choose a food category.';
  if (!it.food_description.trim()) e[`${p}.food_description`] = 'Describe the food.';
  if (!it.unit_code) e[`${p}.unit_code`] = 'Choose a unit.';
  const q = Number(it.quantity_value);
  if (!it.quantity_value.trim() || !Number.isFinite(q) || q <= 0)
    e[`${p}.quantity_value`] = 'Enter a quantity greater than zero.';
  const unit = units.find((u) => u.code === it.unit_code);
  const decimals = it.quantity_value.split('.')[1]?.length ?? 0;
  if (unit && decimals > unit.decimal_places)
    e[`${p}.quantity_value`] = `${unit.display_name} allows ${unit.decimal_places} decimal places.`;
  const prep = it.prepared_at ? new Date(it.prepared_at).getTime() : null;
  const useBy = it.declared_use_by_at ? new Date(it.declared_use_by_at).getTime() : null;
  if (prep && useBy && useBy < prep)
    e[`${p}.declared_use_by_at`] = 'Use-by time cannot be before preparation time.';
  if (submit && prep && prep > now + 5 * 60_000)
    e[`${p}.prepared_at`] = 'Preparation time cannot be in the future.';
  return e;
}

/** Client-side checks mirroring the API; the server remains the source of truth. */
export function validate(
  f: DonationForm,
  units: MeasurementUnit[],
  mode: 'draft' | 'submit',
  now = Date.now(),
): FormErrors {
  const e: FormErrors = {};
  const a = f.address;
  if (!a.line1.trim()) e['pickup_address.line1'] = 'Enter the pickup address.';
  if (!a.city.trim()) e['pickup_address.city'] = 'Enter the city.';
  if (!a.region.trim()) e['pickup_address.region'] = 'Enter the state / region.';
  if (!/^[A-Za-z]{2}$/.test(a.country_code.trim()))
    e['pickup_address.country_code'] = 'Use a two-letter country code.';
  const hasLat = f.latitude.trim() !== '';
  if (hasLat !== (f.longitude.trim() !== ''))
    e['pickup_location'] = 'Enter both latitude and longitude, or neither.';
  const from = fromLocalInput(f.available_from);
  const until = fromLocalInput(f.available_until);
  if (!from) e['available_from'] = 'Enter when pickup can start.';
  if (!until) e['available_until'] = 'Enter when pickup must end.';
  if (from && until && new Date(until) <= new Date(from))
    e['available_until'] = 'Must be later than the start of availability.';
  if (mode === 'submit' && until && new Date(until).getTime() <= now)
    e['available_until'] = 'The availability window has already ended.';
  if (!f.items.length) e['items'] = 'Add at least one food item.';
  f.items.forEach((it, i) => Object.assign(e, validateItem(it, i, units, mode === 'submit', now)));
  return e;
}

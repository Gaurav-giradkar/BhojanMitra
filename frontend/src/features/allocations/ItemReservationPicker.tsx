import { TextField } from '../../components/ui/Field';
import { fmtDate } from '../donations/labels';
import type { ItemAvailability } from './types';

export const toMilli = (v: string) => Math.round(Number(v || '0') * 1000);
export const fromMilli = (m: number) => (m / 1000).toString();

/** Items of the bucket still allocatable (after verified reservations and legacy bucket holds), earliest use-by first. */
export function bucketItems(items: ItemAvailability[], cat: string, unit: string) {
  return items
    .filter(
      (i) =>
        i.food_category_code === cat && i.unit_code === unit && Number(i.allocatable_quantity) > 0,
    )
    .sort((a, b) => {
      const ea = a.declared_use_by_at ? Date.parse(a.declared_use_by_at) : Infinity;
      const eb = b.declared_use_by_at ? Date.parse(b.declared_use_by_at) : Infinity;
      return ea - eb || a.position - b.position;
    });
}

/** Suggestion only: fills the target quantity from the earliest-expiring items. The admin must confirm. */
export function suggest(items: ItemAvailability[], target: string): Record<string, string> {
  let left = toMilli(target);
  const out: Record<string, string> = {};
  for (const i of items) {
    const take = Math.max(0, Math.min(left, toMilli(i.allocatable_quantity)));
    out[i.donation_item_id] = take > 0 ? fromMilli(take) : '';
    left -= take;
  }
  return out;
}

export function ItemReservationPicker({
  items,
  qty,
  onChange,
  testPrefix,
}: {
  items: ItemAvailability[];
  qty: Record<string, string>;
  onChange: (next: Record<string, string>) => void;
  testPrefix: string;
}) {
  if (!items.length)
    return (
      <p className="text-sm text-chili" data-testid={`${testPrefix}-no-items`}>
        No donation item in this category and unit has unreserved quantity.
      </p>
    );
  return (
    <fieldset
      className="space-y-2 rounded-lg border border-line p-3 sm:col-span-2"
      data-testid={`${testPrefix}-items`}
    >
      <legend className="px-1 text-sm font-semibold">
        Exact items to reserve (suggested by earliest use-by — check and edit; quantities held by
        unresolved historical offers are excluded)
      </legend>
      {items.map((i) => (
        <div key={i.donation_item_id} className="grid gap-2 sm:grid-cols-[1fr_140px] sm:items-end">
          <p className="text-sm">
            <b>{i.food_description}</b> · up to {Number(i.allocatable_quantity)} of{' '}
            {Number(i.quantity_value)} {i.unit_code} reservable · use by{' '}
            {fmtDate(i.declared_use_by_at)}
          </p>
          <TextField
            label="Reserve"
            inputMode="decimal"
            value={qty[i.donation_item_id] ?? ''}
            onChange={(e) => onChange({ ...qty, [i.donation_item_id]: e.target.value })}
            data-testid={`${testPrefix}-item-qty-${i.donation_item_id}`}
          />
        </div>
      ))}
    </fieldset>
  );
}

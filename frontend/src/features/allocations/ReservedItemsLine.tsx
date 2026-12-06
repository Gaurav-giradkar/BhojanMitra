import type { Allocation } from './types';

/** Exact item-level reservation of an allocation, or a clear notice for unresolved historical provenance. */
export function ReservedItemsLine({ a }: { a: Allocation }) {
  if (a.provenance_status === 'LEGACY_UNRESOLVED')
    return (
      <p
        className="text-xs font-semibold text-chili"
        data-testid={`allocation-provenance-unresolved-${a.id}`}
      >
        Historical allocation: exact donation items were never recorded. It keeps its reservation
        but cannot enter pickup, handover or receipt until an administrator assigns its exact items
        under Operations → Unresolved historical allocations.
      </p>
    );
  return (
    <p className="text-xs text-ink-soft" data-testid={`allocation-reserved-items-${a.id}`}>
      Reserved items{a.reservation_active ? '' : ' (released)'}:{' '}
      {a.reserved_items
        .map((i) => `${i.food_description} ${Number(i.quantity_value)} ${i.unit_code}`)
        .join(' · ')}
    </p>
  );
}

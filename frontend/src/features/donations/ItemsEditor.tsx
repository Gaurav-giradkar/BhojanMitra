import { Plus, Trash2 } from 'lucide-react';
import { Button } from '../../components/ui/Button';
import { SelectField, TextAreaField, TextField } from '../../components/ui/Field';
import { emptyItem, type DonationForm, type FormErrors, type ItemForm } from './donationForm';
import { ITEM_FIELD_LABEL } from './labels';
import type { ActivePolicy, FoodCategory, ItemField, MeasurementUnit } from './types';

interface Ref {
  categories: FoodCategory[];
  units: MeasurementUnit[];
  policy: ActivePolicy | null;
}

const policyNeeds = (policy: ActivePolicy | null, cat: string, field: ItemField) =>
  !!policy?.required_item_fields.some(
    (r) => r.field === field && (!r.category_codes.length || r.category_codes.includes(cat)),
  );

function ItemCard({
  item,
  index,
  errors,
  onChange,
  onRemove,
  refData: r,
}: {
  item: ItemForm;
  index: number;
  errors: FormErrors;
  onChange: (patch: Partial<ItemForm>) => void;
  onRemove?: () => void;
  refData: Ref;
}) {
  const p = `items.${index}`;
  const tid = (f: string) => `item-${index}-${f.replace(/_/g, '-')}-input`;
  const hint = (f: ItemField) =>
    policyNeeds(r.policy, item.food_category_code, f)
      ? 'Required by the eligibility policy.'
      : undefined;
  return (
    <fieldset className="rounded-xl border border-line p-4" data-testid={`donation-item-${index}`}>
      <legend className="px-1 text-sm font-semibold">Food item {index + 1}</legend>
      <div className="grid gap-4 sm:grid-cols-2">
        <SelectField
          label="Food category"
          required
          value={item.food_category_code}
          error={errors[`${p}.food_category_code`]}
          onChange={(e) => onChange({ food_category_code: e.target.value })}
          data-testid={tid('food_category_code')}
        >
          <option value="">Choose…</option>
          {r.categories.map((c) => (
            <option key={c.code} value={c.code}>
              {c.display_name}
            </option>
          ))}
        </SelectField>
        <TextField
          label="What is it?"
          required
          maxLength={500}
          placeholder="e.g. Veg biryani, sealed trays"
          value={item.food_description}
          error={errors[`${p}.food_description`]}
          onChange={(e) => onChange({ food_description: e.target.value })}
          data-testid={tid('food_description')}
        />
        <TextField
          label="Quantity"
          required
          inputMode="decimal"
          value={item.quantity_value}
          error={errors[`${p}.quantity_value`]}
          onChange={(e) => onChange({ quantity_value: e.target.value })}
          data-testid={tid('quantity_value')}
        />
        <SelectField
          label="Unit"
          required
          value={item.unit_code}
          error={errors[`${p}.unit_code`]}
          onChange={(e) => onChange({ unit_code: e.target.value })}
          data-testid={tid('unit_code')}
        >
          <option value="">Choose…</option>
          {r.units.map((u) => (
            <option key={u.code} value={u.code}>
              {u.display_name}
            </option>
          ))}
        </SelectField>
        <TextField
          label={ITEM_FIELD_LABEL.prepared_at}
          type="datetime-local"
          value={item.prepared_at}
          error={errors[`${p}.prepared_at`]}
          hint={hint('prepared_at')}
          onChange={(e) => onChange({ prepared_at: e.target.value })}
          data-testid={tid('prepared_at')}
        />
        <TextField
          label={ITEM_FIELD_LABEL.declared_use_by_at}
          type="datetime-local"
          value={item.declared_use_by_at}
          error={errors[`${p}.declared_use_by_at`]}
          hint={hint('declared_use_by_at')}
          onChange={(e) => onChange({ declared_use_by_at: e.target.value })}
          data-testid={tid('declared_use_by_at')}
        />
        <TextAreaField
          label={ITEM_FIELD_LABEL.handling_notes}
          rows={2}
          maxLength={2000}
          className="sm:col-span-2"
          value={item.handling_notes}
          error={errors[`${p}.handling_notes`]}
          hint={hint('handling_notes') ?? 'Storage, packaging or allergen notes for this item.'}
          onChange={(e) => onChange({ handling_notes: e.target.value })}
          data-testid={tid('handling_notes')}
        />
      </div>
      {onRemove && (
        <div className="mt-3 flex justify-end">
          <Button
            variant="ghost"
            size="sm"
            icon={<Trash2 size={14} />}
            onClick={onRemove}
            data-testid={`remove-item-${index}-button`}
          >
            Remove item
          </Button>
        </div>
      )}
    </fieldset>
  );
}

export function ItemsEditor({
  form,
  errors,
  set,
  refData,
}: {
  form: DonationForm;
  errors: FormErrors;
  set: (patch: Partial<DonationForm>) => void;
  refData: Ref;
}) {
  const update = (i: number, patch: Partial<ItemForm>) =>
    set({ items: form.items.map((it, j) => (j === i ? { ...it, ...patch } : it)) });
  return (
    <div className="space-y-4">
      {errors.items && (
        <p className="text-sm text-chili" role="alert">
          {errors.items}
        </p>
      )}
      {form.items.map((it, i) => (
        <ItemCard
          key={it.key}
          item={it}
          index={i}
          errors={errors}
          refData={refData}
          onChange={(patch) => update(i, patch)}
          onRemove={
            form.items.length > 1
              ? () => set({ items: form.items.filter((_, j) => j !== i) })
              : undefined
          }
        />
      ))}
      <Button
        variant="secondary"
        icon={<Plus size={16} />}
        disabled={form.items.length >= 20}
        onClick={() => set({ items: [...form.items, emptyItem()] })}
        data-testid="add-item-button"
      >
        Add another item
      </Button>
    </div>
  );
}

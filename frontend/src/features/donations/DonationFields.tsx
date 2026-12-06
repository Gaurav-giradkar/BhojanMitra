import { TextAreaField, TextField } from '../../components/ui/Field';
import type { DonationForm, FormErrors } from './donationForm';
import type { ActivePolicy } from './types';

type Props = {
  form: DonationForm;
  errors: FormErrors;
  set: (patch: Partial<DonationForm>) => void;
};

const ADDRESS: {
  key: keyof DonationForm['address'];
  label: string;
  required?: boolean;
  wide?: boolean;
}[] = [
  { key: 'line1', label: 'Address line 1', required: true, wide: true },
  { key: 'line2', label: 'Address line 2', wide: true },
  { key: 'locality', label: 'Locality' },
  { key: 'city', label: 'City', required: true },
  { key: 'region', label: 'State / region', required: true },
  { key: 'postal_code', label: 'Postal code' },
  { key: 'country_code', label: 'Country code', required: true },
];

export function PickupFields({ form, errors, set }: Props) {
  return (
    <div className="grid gap-4 sm:grid-cols-2">
      {ADDRESS.map((f) => (
        <TextField
          key={f.key}
          label={f.label}
          required={f.required}
          className={f.wide ? 'sm:col-span-2' : ''}
          maxLength={f.key === 'country_code' ? 2 : 200}
          value={form.address[f.key]}
          error={errors[`pickup_address.${f.key}`]}
          onChange={(e) =>
            set({
              address: {
                ...form.address,
                [f.key]: f.key === 'country_code' ? e.target.value.toUpperCase() : e.target.value,
              },
            })
          }
          data-testid={`pickup-${f.key.replace(/_/g, '-')}-input`}
        />
      ))}
      <TextField
        label="Latitude (optional)"
        inputMode="decimal"
        value={form.latitude}
        error={errors['pickup_location.latitude'] ?? errors.pickup_location}
        onChange={(e) => set({ latitude: e.target.value })}
        data-testid="pickup-latitude-input"
      />
      <TextField
        label="Longitude (optional)"
        inputMode="decimal"
        value={form.longitude}
        error={errors['pickup_location.longitude']}
        onChange={(e) => set({ longitude: e.target.value })}
        data-testid="pickup-longitude-input"
      />
      <TextField
        label="Available from"
        required
        type="datetime-local"
        value={form.available_from}
        error={errors.available_from}
        onChange={(e) => set({ available_from: e.target.value })}
        data-testid="available-from-input"
      />
      <TextField
        label="Available until"
        required
        type="datetime-local"
        value={form.available_until}
        error={errors.available_until}
        hint="Pickup must finish by this time."
        onChange={(e) => set({ available_until: e.target.value })}
        data-testid="available-until-input"
      />
    </div>
  );
}

export function NotesField({ form, errors, set }: Props) {
  return (
    <TextAreaField
      label="Description and pickup instructions"
      maxLength={2000}
      value={form.donor_notes}
      error={errors.donor_notes}
      hint="Anything the pickup team should know: entrance, contact person, packaging."
      onChange={(e) => set({ donor_notes: e.target.value })}
      data-testid="donor-notes-input"
    />
  );
}

export function Declarations({ form, set, policy }: Props & { policy: ActivePolicy }) {
  const cats = new Set(form.items.map((i) => i.food_category_code).filter(Boolean));
  const applicable = policy.declarations.filter(
    (d) => !d.category_codes.length || d.category_codes.some((c) => cats.has(c)),
  );
  if (!applicable.length)
    return (
      <p className="text-sm text-ink-soft">No declarations apply to the selected categories.</p>
    );
  const toggle = (code: string, on: boolean) =>
    set({
      declaration_codes: on
        ? [...new Set([...form.declaration_codes, code])]
        : form.declaration_codes.filter((c) => c !== code),
    });
  return (
    <div className="space-y-3">
      {applicable.map((d) => (
        <label key={d.code} className="flex items-start gap-3 text-sm">
          <input
            type="checkbox"
            className="mt-1 h-4 w-4 accent-[var(--color-leaf)]"
            checked={form.declaration_codes.includes(d.code)}
            onChange={(e) => toggle(d.code, e.target.checked)}
            data-testid={`declaration-${d.code}-checkbox`}
          />
          <span>{d.text}</span>
        </label>
      ))}
      <p className="text-xs text-ink-soft">
        Policy {policy.version}. Unconfirmed declarations may make the donation ineligible.
      </p>
    </div>
  );
}

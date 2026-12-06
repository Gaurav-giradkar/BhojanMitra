import { Crosshair } from 'lucide-react';
import { useState } from 'react';
import { Button } from '../../components/ui/Button';
import { TextField } from '../../components/ui/Field';
import type { OrgForm } from './orgForm';

type Errors = Partial<Record<keyof OrgForm, string>>;
interface Props {
  form: OrgForm;
  errors: Errors;
  set: (patch: Partial<OrgForm>) => void;
}

const bind = (form: OrgForm, set: Props['set'], errors: Errors, key: keyof OrgForm) => ({
  value: form[key],
  error: errors[key],
  onChange: (e: React.ChangeEvent<HTMLInputElement>) =>
    set({ [key]: key === 'country_code' ? e.target.value.toUpperCase() : e.target.value }),
  'data-testid': `org-${key.replace(/_/g, '-')}-input`,
});

export function DetailsFields({ form, errors, set }: Props) {
  const b = (k: keyof OrgForm) => bind(form, set, errors, k);
  return (
    <div className="grid gap-4 sm:grid-cols-2">
      <TextField
        label="Legal name"
        required
        maxLength={200}
        {...b('legal_name')}
        hint="As registered with the authorities."
        className="sm:col-span-2"
      />
      <TextField
        label="Display name"
        required
        maxLength={160}
        {...b('display_name')}
        hint="Shown to partners and volunteers."
      />
      <TextField
        label="Registration / reference number"
        maxLength={100}
        {...b('registration_reference')}
        hint="Where applicable (e.g. company, trust or FSSAI registration)."
      />
      <TextField label="Contact email" type="email" maxLength={320} {...b('email')} />
      <TextField
        label="Contact phone"
        type="tel"
        maxLength={32}
        {...b('phone')}
        placeholder="+91 98765 43210"
      />
    </div>
  );
}

export function AddressFields({ form, errors, set }: Props) {
  const b = (k: keyof OrgForm) => bind(form, set, errors, k);
  const [geo, setGeo] = useState<string | null>(null);
  const locate = () => {
    if (!navigator.geolocation) return setGeo('Location is not available in this browser.');
    setGeo('Requesting your location…');
    navigator.geolocation.getCurrentPosition(
      (p) => {
        set({ latitude: p.coords.latitude.toFixed(6), longitude: p.coords.longitude.toFixed(6) });
        setGeo(
          `Location captured (±${Math.round(p.coords.accuracy)} m). Check it matches the pickup/receiving address.`,
        );
      },
      (err) => setGeo(`Could not get location: ${err.message}`),
      { enableHighAccuracy: true, timeout: 10000 },
    );
  };
  return (
    <div className="grid gap-4 sm:grid-cols-2">
      <TextField
        label="Address line 1"
        required
        maxLength={200}
        {...b('line1')}
        className="sm:col-span-2"
      />
      <TextField label="Address line 2" maxLength={200} {...b('line2')} className="sm:col-span-2" />
      <TextField label="Locality" maxLength={120} {...b('locality')} />
      <TextField label="City" required maxLength={120} {...b('city')} />
      <TextField label="State / region" required maxLength={120} {...b('region')} />
      <TextField label="Postal code" maxLength={20} {...b('postal_code')} />
      <TextField
        label="Country code"
        required
        maxLength={2}
        {...b('country_code')}
        hint="ISO 3166 two-letter code."
      />
      <fieldset className="rounded-xl border border-line p-4 sm:col-span-2">
        <legend className="px-1 text-sm font-medium">Location (optional)</legend>
        <p className="text-xs text-ink-soft">
          Used later for distance checks. Map selection arrives in a later release; the address
          above remains the primary reference.
        </p>
        <div className="mt-3 grid gap-4 sm:grid-cols-[1fr_1fr_auto] sm:items-end">
          <TextField label="Latitude" inputMode="decimal" {...b('latitude')} />
          <TextField label="Longitude" inputMode="decimal" {...b('longitude')} />
          <Button
            variant="secondary"
            icon={<Crosshair size={16} />}
            onClick={locate}
            data-testid="org-use-location-button"
          >
            Use my location
          </Button>
        </div>
        {geo && (
          <p className="mt-2 text-xs text-ink-soft" role="status">
            {geo}
          </p>
        )}
      </fieldset>
    </div>
  );
}

import type { Organization, OrgType } from '../../types/api';

export interface OrgForm {
  organization_type: OrgType | '';
  legal_name: string;
  display_name: string;
  registration_reference: string;
  email: string;
  phone: string;
  line1: string;
  line2: string;
  locality: string;
  city: string;
  region: string;
  postal_code: string;
  country_code: string;
  latitude: string;
  longitude: string;
}

export const EMPTY_FORM: OrgForm = {
  organization_type: '',
  legal_name: '',
  display_name: '',
  registration_reference: '',
  email: '',
  phone: '',
  line1: '',
  line2: '',
  locality: '',
  city: '',
  region: '',
  postal_code: '',
  country_code: 'IN',
  latitude: '',
  longitude: '',
};

export function formFromOrg(o: Organization): OrgForm {
  const a = o.address;
  return {
    organization_type: o.organization_type,
    legal_name: o.legal_name,
    display_name: o.display_name,
    registration_reference: o.registration_reference ?? '',
    email: o.email ?? '',
    phone: o.phone ?? '',
    line1: a.line1,
    line2: a.line2 ?? '',
    locality: a.locality ?? '',
    city: a.city,
    region: a.region,
    postal_code: a.postal_code ?? '',
    country_code: a.country_code,
    latitude: o.location ? String(o.location.latitude) : '',
    longitude: o.location ? String(o.location.longitude) : '',
  };
}

const opt = (v: string) => (v.trim() ? v.trim() : null);

export function toPayload(f: OrgForm, includeType: boolean) {
  const lat = f.latitude.trim();
  const lng = f.longitude.trim();
  return {
    ...(includeType && { organization_type: f.organization_type }),
    legal_name: f.legal_name.trim(),
    display_name: f.display_name.trim(),
    registration_reference: opt(f.registration_reference),
    email: opt(f.email),
    phone: opt(f.phone),
    address: {
      line1: f.line1.trim(),
      line2: opt(f.line2),
      locality: opt(f.locality),
      city: f.city.trim(),
      region: f.region.trim(),
      postal_code: opt(f.postal_code),
      country_code: f.country_code.trim().toUpperCase(),
    },
    location: lat && lng ? { latitude: Number(lat), longitude: Number(lng) } : null,
  };
}

export type Step = 'type' | 'details' | 'address';

/** Client checks mirror backend schema limits; the server remains authoritative. */
export function validate(step: Step, f: OrgForm): Partial<Record<keyof OrgForm, string>> {
  const e: Partial<Record<keyof OrgForm, string>> = {};
  if (step === 'type' && !f.organization_type) e.organization_type = 'Choose an organization type.';
  if (step === 'details') {
    if (!f.legal_name.trim()) e.legal_name = 'Legal name is required.';
    if (!f.display_name.trim()) e.display_name = 'Display name is required.';
    if (f.email && !/^\S+@\S+\.\S+$/.test(f.email)) e.email = 'Enter a valid email address.';
    if (f.phone && !/^\+?[0-9][0-9 -]{5,30}$/.test(f.phone))
      e.phone = 'Use digits, spaces or dashes, e.g. +91 98765 43210.';
  }
  if (step === 'address') {
    if (!f.line1.trim()) e.line1 = 'Address line 1 is required.';
    if (!f.city.trim()) e.city = 'City is required.';
    if (!f.region.trim()) e.region = 'State / region is required.';
    if (!/^[A-Za-z]{2}$/.test(f.country_code.trim()))
      e.country_code = 'Use a 2-letter country code, e.g. IN.';
    const lat = f.latitude.trim();
    const lng = f.longitude.trim();
    if (!!lat !== !!lng) e.latitude = 'Enter both latitude and longitude, or leave both empty.';
    if (lat && (Number.isNaN(Number(lat)) || Math.abs(Number(lat)) > 90))
      e.latitude = 'Latitude must be between -90 and 90.';
    if (lng && (Number.isNaN(Number(lng)) || Math.abs(Number(lng)) > 180))
      e.longitude = 'Longitude must be between -180 and 180.';
  }
  return e;
}

/** Maps server field paths (e.g. "address.city") to form keys. */
export function serverFieldErrors(
  details: Record<string, string>,
): Partial<Record<keyof OrgForm, string>> {
  const out: Partial<Record<keyof OrgForm, string>> = {};
  for (const [path, reason] of Object.entries(details)) {
    const key = path.split('.').pop() as keyof OrgForm;
    out[key] = reason;
  }
  return out;
}

import { Building2, HandHeart } from 'lucide-react';
import { useEffect, useState } from 'react';
import { useNavigate } from 'react-router-dom';
import { ORG_TYPE_LABEL } from '../../components/ui/labels';
import { Button } from '../../components/ui/Button';
import { PageHeader } from '../../components/ui/PageHeader';
import { Banner, Card } from '../../components/ui/Surface';
import { ApiError, apiRequest } from '../../lib/apiClient';
import { fieldErrors, newIdempotencyKey } from '../../lib/useApi';
import type { Organization, OrgType } from '../../types/api';
import { useAuth } from '../auth/authContext';
import { useActiveOrg } from './ActiveOrgContext';
import { AddressFields, DetailsFields } from './OrgFields';
import {
  EMPTY_FORM,
  serverFieldErrors,
  toPayload,
  validate,
  type OrgForm,
  type Step,
} from './orgForm';

const STEPS: { id: Step | 'review'; label: string }[] = [
  { id: 'type', label: 'Type' },
  { id: 'details', label: 'Details' },
  { id: 'address', label: 'Address' },
  { id: 'review', label: 'Review' },
];

interface Draft {
  form: OrgForm;
  step: number;
  key: string;
}

const TYPES: { id: OrgType; icon: typeof HandHeart; text: string }[] = [
  {
    id: 'DONOR',
    icon: HandHeart,
    text: 'Restaurants, caterers, hotels, bakeries and others with surplus food to give.',
  },
  {
    id: 'RECIPIENT',
    icon: Building2,
    text: 'NGOs and community kitchens that receive and distribute food.',
  },
];

function useDraft(uid: string) {
  const storageKey = `bm.orgDraft.${uid}`;
  const [draft, setDraft] = useState<Draft>(() => {
    const raw = localStorage.getItem(storageKey);
    return raw
      ? (JSON.parse(raw) as Draft)
      : { form: EMPTY_FORM, step: 0, key: newIdempotencyKey() };
  });
  useEffect(() => localStorage.setItem(storageKey, JSON.stringify(draft)), [draft, storageKey]);
  return {
    draft,
    setDraft,
    clear: () => localStorage.removeItem(storageKey),
    hadDraft: localStorage.getItem(storageKey) !== null,
  };
}

function Stepper({ current }: { current: number }) {
  return (
    <ol className="mb-6 grid grid-cols-4 gap-2" aria-label="Progress">
      {STEPS.map((s, i) => (
        <li
          key={s.id}
          aria-current={i === current ? 'step' : undefined}
          className="text-xs font-semibold"
        >
          <div className={`h-1.5 rounded-full ${i <= current ? 'bg-turmeric' : 'bg-line'}`} />
          <span className={`mt-1.5 block ${i === current ? 'text-ink' : 'text-ink-soft'}`}>
            {i + 1}. {s.label}
          </span>
        </li>
      ))}
    </ol>
  );
}

function Review({ form }: { form: OrgForm }) {
  const rows: [string, string][] = [
    ['Type', form.organization_type ? ORG_TYPE_LABEL[form.organization_type] : '—'],
    ['Legal name', form.legal_name],
    ['Display name', form.display_name],
    ['Registration / reference', form.registration_reference || '—'],
    ['Email', form.email || '—'],
    ['Phone', form.phone || '—'],
    [
      'Address',
      [
        form.line1,
        form.line2,
        form.locality,
        form.city,
        form.region,
        form.postal_code,
        form.country_code,
      ]
        .filter(Boolean)
        .join(', '),
    ],
    [
      'Location',
      form.latitude && form.longitude ? `${form.latitude}, ${form.longitude}` : 'Not provided',
    ],
  ];
  return (
    <dl className="divide-y divide-line/70" data-testid="org-review">
      {rows.map(([k, v]) => (
        <div key={k} className="grid gap-1 py-2.5 sm:grid-cols-[200px_1fr]">
          <dt className="text-sm text-ink-soft">{k}</dt>
          <dd className="text-sm font-medium break-words">{v}</dd>
        </div>
      ))}
    </dl>
  );
}

export function OnboardingPage() {
  const { firebaseUser, reloadMe } = useAuth();
  const { setActiveId } = useActiveOrg();
  const navigate = useNavigate();
  const { draft, setDraft, clear, hadDraft } = useDraft(firebaseUser?.uid ?? 'anon');
  const [errors, setErrors] = useState<Partial<Record<keyof OrgForm, string>>>({});
  const [submitError, setSubmitError] = useState<ApiError | null>(null);
  const [submitting, setSubmitting] = useState(false);
  const { form, step } = draft;
  const set = (patch: Partial<OrgForm>) =>
    setDraft((d) => ({ ...d, form: { ...d.form, ...patch } }));
  const go = (n: number) => setDraft((d) => ({ ...d, step: n }));

  const next = () => {
    const e = validate(STEPS[step]!.id as Step, form);
    setErrors(e);
    if (!Object.keys(e).length) go(step + 1);
  };

  const submit = async () => {
    setSubmitting(true);
    setSubmitError(null);
    try {
      const res = await apiRequest<Organization>('/organizations', {
        method: 'POST',
        body: toPayload(form, true),
        idempotencyKey: draft.key,
      });
      clear();
      setActiveId(res.data.id);
      await reloadMe();
      navigate(`/organizations/${res.data.id}?registered=1`, { replace: true });
    } catch (err) {
      const fe = serverFieldErrors(fieldErrors(err));
      setErrors(fe);
      setSubmitError(err instanceof ApiError ? err : new ApiError(0, 'UNKNOWN', String(err)));
    } finally {
      setSubmitting(false);
    }
  };

  return (
    <div className="mx-auto max-w-3xl">
      <PageHeader
        title="Register your organization"
        crumbs={[{ label: 'Home', to: '/home' }, { label: 'Register organization' }]}
        description="An administrator verifies every organization before it can donate or receive food."
      />
      {hadDraft && step > 0 && (
        <p className="mb-4 text-xs text-ink-soft" data-testid="org-draft-notice">
          Draft saved on this device. It is not submitted until you confirm on the review step.
        </p>
      )}
      <Stepper current={step} />
      <Card testId={`onboarding-step-${STEPS[step]!.id}`}>
        {step === 0 && (
          <fieldset>
            <legend className="mb-3 font-medium">
              What kind of organization is this?{' '}
              <span className="text-chili" aria-hidden>
                *
              </span>
            </legend>
            <div className="grid gap-3 sm:grid-cols-2">
              {TYPES.map(({ id, icon: Icon, text }) => (
                <label
                  key={id}
                  className={`cursor-pointer rounded-xl border-2 p-4 transition-colors ${form.organization_type === id ? 'border-turmeric bg-turmeric-soft/40' : 'border-line hover:border-ink/30'}`}
                >
                  <input
                    type="radio"
                    name="organization_type"
                    value={id}
                    checked={form.organization_type === id}
                    onChange={() => set({ organization_type: id })}
                    className="sr-only"
                    data-testid={`org-type-${id.toLowerCase()}`}
                  />
                  <Icon size={22} aria-hidden />
                  <p className="mt-2 font-semibold">{ORG_TYPE_LABEL[id]}</p>
                  <p className="mt-1 text-sm text-ink-soft">{text}</p>
                </label>
              ))}
            </div>
            {errors.organization_type && (
              <p className="mt-2 text-sm text-chili" role="alert">
                {errors.organization_type}
              </p>
            )}
          </fieldset>
        )}
        {step === 1 && <DetailsFields form={form} errors={errors} set={set} />}
        {step === 2 && <AddressFields form={form} errors={errors} set={set} />}
        {step === 3 && (
          <div className="space-y-4">
            <Review form={form} />
            <Banner tone="info" title="Supporting documents">
              Document upload is not enabled for this pilot. If the reviewer needs evidence, they
              will request more information and you can update these details.
            </Banner>
            {submitError && (
              <Banner
                tone="danger"
                title="Registration was not submitted"
                testId="org-submit-error"
              >
                {submitError.message}{' '}
                <code className="font-mono text-xs">({submitError.code})</code>
              </Banner>
            )}
          </div>
        )}
        <div className="mt-6 flex flex-col-reverse gap-3 border-t border-line/70 pt-4 sm:flex-row sm:justify-between">
          <Button
            variant="ghost"
            disabled={step === 0 || submitting}
            onClick={() => go(step - 1)}
            data-testid="onboarding-back-button"
          >
            Back
          </Button>
          {step < 3 ? (
            <Button onClick={next} data-testid="onboarding-next-button">
              Continue
            </Button>
          ) : (
            <Button
              onClick={() => void submit()}
              loading={submitting}
              data-testid="onboarding-submit-button"
            >
              Submit for verification
            </Button>
          )}
        </div>
      </Card>
    </div>
  );
}

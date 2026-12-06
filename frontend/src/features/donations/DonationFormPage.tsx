import { Send, Save } from 'lucide-react';
import { useRef, useState } from 'react';
import { Link, useNavigate, useParams } from 'react-router-dom';
import { Button } from '../../components/ui/Button';
import { PageHeader } from '../../components/ui/PageHeader';
import { Banner, Card, ErrorState, Skeleton } from '../../components/ui/Surface';
import { ApiError, apiRequest } from '../../lib/apiClient';
import { fieldErrors, newIdempotencyKey, useApiQuery } from '../../lib/useApi';
import type { Organization } from '../../types/api';
import { Declarations, NotesField, PickupFields } from './DonationFields';
import {
  emptyForm,
  formFromDetail,
  toPayload,
  validate,
  type DonationForm,
  type FormErrors,
} from './donationForm';
import { DonorGate } from './DonorGate';
import { ItemsEditor } from './ItemsEditor';
import type { ActivePolicy, DonationDetail, FoodCategory, MeasurementUnit } from './types';

const asApiError = (x: unknown) =>
  x instanceof ApiError ? x : new ApiError(0, 'UNKNOWN', String(x));

export function DonationEditor({
  orgId,
  initial,
  existingId,
}: {
  orgId: string;
  initial: DonationForm;
  existingId?: string;
}) {
  const navigate = useNavigate();
  const categories = useApiQuery<FoodCategory[]>('/reference/food-categories');
  const units = useApiQuery<MeasurementUnit[]>('/reference/measurement-units');
  const policy = useApiQuery<ActivePolicy | null>('/eligibility-policy/active');
  const [form, setForm] = useState(initial);
  const [errors, setErrors] = useState<FormErrors>({});
  const [busy, setBusy] = useState<'draft' | 'submit' | null>(null);
  const [err, setErr] = useState<{ title: string; error: ApiError } | null>(null);
  const [donationId, setDonationId] = useState(existingId ?? null);
  const inFlight = useRef(false);
  const createKey = useRef(newIdempotencyKey());
  const submitKey = useRef(newIdempotencyKey());
  const set = (patch: Partial<DonationForm>) => setForm((f) => ({ ...f, ...patch }));

  const save = async (): Promise<string> => {
    const body = toPayload(form);
    const opts = { body, activeOrganizationId: orgId };
    if (donationId) {
      await apiRequest(`/donations/${donationId}`, { ...opts, method: 'PATCH' });
      return donationId;
    }
    const res = await apiRequest<DonationDetail>('/donations', {
      ...opts,
      method: 'POST',
      idempotencyKey: createKey.current,
    });
    setDonationId(res.data.id);
    return res.data.id;
  };

  const run = async (mode: 'draft' | 'submit') => {
    if (inFlight.current) return;
    const e = validate(form, units.data ?? [], mode);
    setErrors(e);
    if (Object.keys(e).length) return;
    inFlight.current = true;
    setBusy(mode);
    setErr(null);
    let savedId: string | null = null;
    try {
      savedId = await save();
      if (mode === 'submit') {
        await apiRequest(`/donations/${savedId}/submit`, {
          method: 'POST',
          body: { declaration_codes: form.declaration_codes },
          idempotencyKey: submitKey.current,
          activeOrganizationId: orgId,
        });
      }
      navigate(`/donor/donations/${savedId}`, {
        state: { notice: mode === 'submit' ? 'submitted' : 'saved' },
      });
    } catch (x) {
      const apiErr = asApiError(x);
      if (apiErr.status !== 0) submitKey.current = newIdempotencyKey();
      setErrors(fieldErrors(x));
      setErr({
        title: savedId ? 'Draft saved, but it was not submitted' : 'The donation was not saved',
        error: apiErr,
      });
    } finally {
      inFlight.current = false;
      setBusy(null);
    }
  };

  if (categories.loading || units.loading || policy.loading) return <Skeleton rows={6} />;
  const loadErr = categories.error ?? units.error ?? policy.error;
  if (loadErr)
    return (
      <ErrorState
        error={loadErr}
        onRetry={() => (categories.reload(), units.reload(), policy.reload())}
      />
    );
  const refData = {
    categories: categories.data ?? [],
    units: units.data ?? [],
    policy: policy.data ?? null,
  };

  return (
    <div className="space-y-6" data-testid="donation-editor">
      <Card title="Food items">
        <ItemsEditor form={form} errors={errors} set={set} refData={refData} />
      </Card>
      <Card title="Pickup address and availability">
        <PickupFields form={form} errors={errors} set={set} />
      </Card>
      <Card title="Description and instructions">
        <NotesField form={form} errors={errors} set={set} />
      </Card>
      <Card title="Eligibility declarations">
        {refData.policy ? (
          <Declarations form={form} errors={errors} set={set} policy={refData.policy} />
        ) : (
          <Banner
            tone="info"
            title="No eligibility policy is published yet"
            testId="form-no-policy"
          >
            You can still submit. The donation will wait as “Awaiting eligibility check” and will
            not become available until a policy is published and the check passes.
          </Banner>
        )}
      </Card>
      <Banner tone="info" title="Photos" testId="photos-after-save-note">
        Save the draft first; you can then add up to 6 photos from the donation page.
      </Banner>
      {err && (
        <Banner tone="danger" title={err.title} testId="donation-form-error">
          {err.error.message} <code className="font-mono text-xs">({err.error.code})</code>
          {err.error.code === 'IDEMPOTENCY_KEY_REUSE' && (
            <> An earlier attempt may already have saved it — check your donations list.</>
          )}
        </Banner>
      )}
      {Object.keys(errors).length > 0 && !err && (
        <Banner
          tone="danger"
          title="Please fix the highlighted fields"
          testId="donation-form-invalid"
        />
      )}
      <div className="flex flex-col-reverse gap-3 sm:flex-row sm:justify-end">
        <Link to={donationId ? `/donor/donations/${donationId}` : '/donor'}>
          <Button variant="ghost" disabled={!!busy} className="w-full">
            Cancel
          </Button>
        </Link>
        <Button
          variant="secondary"
          icon={<Save size={16} />}
          loading={busy === 'draft'}
          disabled={!!busy}
          onClick={() => void run('draft')}
          data-testid="save-draft-button"
        >
          Save draft
        </Button>
        <Button
          icon={<Send size={16} />}
          loading={busy === 'submit'}
          disabled={!!busy}
          onClick={() => void run('submit')}
          data-testid="submit-donation-button"
        >
          Submit donation
        </Button>
      </div>
    </div>
  );
}

function CreateForm({ orgId }: { orgId: string }) {
  const org = useApiQuery<Organization>(`/organizations/${orgId}`);
  if (org.loading) return <Skeleton rows={6} />;
  const initial = emptyForm(org.data?.address, org.data?.location);
  return <DonationEditor orgId={orgId} initial={initial} />;
}

function EditForm({ orgId, id }: { orgId: string; id: string }) {
  const q = useApiQuery<DonationDetail>(`/donations/${id}`, orgId);
  if (q.loading) return <Skeleton rows={6} />;
  if (q.error) return <ErrorState error={q.error} onRetry={q.reload} />;
  if (q.data!.status !== 'DRAFT')
    return (
      <Banner tone="warning" title="Only drafts can be edited" testId="edit-not-draft">
        This donation has been submitted.{' '}
        <Link className="underline" to={`/donor/donations/${id}`}>
          Back to the donation
        </Link>
      </Banner>
    );
  return <DonationEditor orgId={orgId} initial={formFromDetail(q.data!)} existingId={id} />;
}

export function DonationFormPage() {
  const { id } = useParams();
  return (
    <div className="mx-auto max-w-4xl">
      <PageHeader
        title={id ? 'Edit draft donation' : 'Create donation'}
        crumbs={[
          { label: 'Donor', to: '/donor' },
          { label: 'Donations', to: '/donor/donations' },
          { label: id ? 'Edit' : 'New' },
        ]}
        description="Status and eligibility are decided by the server after you submit."
      />
      <DonorGate>
        {(orgId) => (id ? <EditForm orgId={orgId} id={id} /> : <CreateForm orgId={orgId} />)}
      </DonorGate>
    </div>
  );
}

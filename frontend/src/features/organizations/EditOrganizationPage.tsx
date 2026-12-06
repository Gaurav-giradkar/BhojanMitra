import { useState } from 'react';
import { useNavigate, useParams } from 'react-router-dom';
import { Button } from '../../components/ui/Button';
import { PageHeader } from '../../components/ui/PageHeader';
import { Banner, Card, ErrorState, Skeleton } from '../../components/ui/Surface';
import { ApiError, apiRequest } from '../../lib/apiClient';
import { fieldErrors, useApiQuery } from '../../lib/useApi';
import type { Organization } from '../../types/api';
import { useAuth } from '../auth/authContext';
import { AddressFields, DetailsFields } from './OrgFields';
import { formFromOrg, serverFieldErrors, toPayload, validate, type OrgForm } from './orgForm';

function EditForm({ org }: { org: Organization }) {
  const navigate = useNavigate();
  const { reloadMe } = useAuth();
  const [form, setForm] = useState<OrgForm>(() => formFromOrg(org));
  const [errors, setErrors] = useState<Partial<Record<keyof OrgForm, string>>>({});
  const [saving, setSaving] = useState(false);
  const [err, setErr] = useState<ApiError | null>(null);
  const set = (patch: Partial<OrgForm>) => setForm((f) => ({ ...f, ...patch }));

  const save = async () => {
    const e = { ...validate('details', form), ...validate('address', form) };
    setErrors(e);
    if (Object.keys(e).length) return;
    setSaving(true);
    setErr(null);
    try {
      await apiRequest(`/organizations/${org.id}`, {
        method: 'PATCH',
        body: toPayload(form, false),
      });
      await reloadMe();
      navigate(`/organizations/${org.id}`);
    } catch (x) {
      setErrors(serverFieldErrors(fieldErrors(x)));
      setErr(x instanceof ApiError ? x : new ApiError(0, 'UNKNOWN', String(x)));
    } finally {
      setSaving(false);
    }
  };

  return (
    <div className="space-y-6">
      {org.review_state === 'INFORMATION_REQUESTED' && org.latest_decision?.reason && (
        <Banner tone="warning" title="Reviewer request">
          {org.latest_decision.reason}
        </Banner>
      )}
      <Card title="Details">
        <DetailsFields form={form} errors={errors} set={set} />
      </Card>
      <Card title="Address and location">
        <AddressFields form={form} errors={errors} set={set} />
      </Card>
      {err && (
        <Banner tone="danger" title="Changes were not saved" testId="org-edit-error">
          {err.message} <code className="font-mono text-xs">({err.code})</code>
        </Banner>
      )}
      <div className="flex justify-end gap-3">
        <Button variant="ghost" onClick={() => navigate(-1)} disabled={saving}>
          Cancel
        </Button>
        <Button onClick={() => void save()} loading={saving} data-testid="org-save-button">
          Save changes
        </Button>
      </div>
    </div>
  );
}

export function EditOrganizationPage() {
  const { id } = useParams();
  const q = useApiQuery<Organization>(`/organizations/${id}`);
  if (q.loading) return <Skeleton rows={6} />;
  if (q.error) return <ErrorState error={q.error} onRetry={q.reload} />;
  const org = q.data!;
  return (
    <div className="mx-auto max-w-3xl">
      <PageHeader
        title="Edit organization"
        crumbs={[
          { label: 'Home', to: '/home' },
          { label: org.display_name, to: `/organizations/${org.id}` },
          { label: 'Edit' },
        ]}
        description="Organization type and verification status cannot be changed here."
      />
      <EditForm org={org} />
    </div>
  );
}

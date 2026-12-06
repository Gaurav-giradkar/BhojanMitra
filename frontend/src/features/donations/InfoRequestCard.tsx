import { useRef, useState } from 'react';
import { Button } from '../../components/ui/Button';
import { TextAreaField, TextField } from '../../components/ui/Field';
import { Banner, Card } from '../../components/ui/Surface';
import { ApiError, apiRequest } from '../../lib/apiClient';
import { fieldErrors, useApiQuery } from '../../lib/useApi';
import { fromLocalInput } from './donationForm';
import { ITEM_FIELD_LABEL } from './labels';
import type { ActivePolicy, DonationDetail, ItemField, RequestedInformation } from './types';

type Values = Record<string, string>;

function buildBody(
  d: DonationDetail,
  req: RequestedInformation,
  v: Values,
  codes: string[],
  note: string,
) {
  const items = d.items
    .map((it) => {
      const out: Record<string, string | null> = { item_id: it.id };
      req.item_fields.forEach((f) => {
        const raw = v[`${it.id}.${f}`];
        if (raw) out[f] = f === 'handling_notes' ? raw.trim() : fromLocalInput(raw);
      });
      return out;
    })
    .filter((o) => Object.keys(o).length > 1);
  return { items, declaration_codes: codes, response_note: note.trim() || null };
}

export function InfoRequestCard({
  d,
  req,
  orgId,
  onDone,
}: {
  d: DonationDetail;
  req: RequestedInformation;
  orgId: string;
  onDone: () => void;
}) {
  const policy = useApiQuery<ActivePolicy | null>('/eligibility-policy/active');
  const [values, setValues] = useState<Values>({});
  const [codes, setCodes] = useState<string[]>([]);
  const [note, setNote] = useState('');
  const [busy, setBusy] = useState(false);
  const [err, setErr] = useState<ApiError | null>(null);
  const inFlight = useRef(false);
  const declText = (code: string) =>
    policy.data?.declarations.find((x) => x.code === code)?.text ?? code;

  const send = async () => {
    if (inFlight.current) return;
    inFlight.current = true;
    setBusy(true);
    setErr(null);
    try {
      await apiRequest(`/donations/${d.id}/eligibility-information`, {
        method: 'POST',
        body: buildBody(d, req, values, codes, note),
        activeOrganizationId: orgId,
      });
      onDone();
    } catch (x) {
      setErr(x instanceof ApiError ? x : new ApiError(0, 'UNKNOWN', String(x)));
    } finally {
      inFlight.current = false;
      setBusy(false);
    }
  };

  const fe = fieldErrors(err);
  const input = (itemId: string, f: ItemField) => {
    const common = {
      label: ITEM_FIELD_LABEL[f],
      value: values[`${itemId}.${f}`] ?? '',
      'data-testid': `info-${itemId}-${f}-input`,
    };
    const onChange = (e: { target: { value: string } }) =>
      setValues((s) => ({ ...s, [`${itemId}.${f}`]: e.target.value }));
    return f === 'handling_notes' ? (
      <TextAreaField key={f} rows={2} {...common} onChange={onChange} />
    ) : (
      <TextField key={f} type="datetime-local" {...common} onChange={onChange} />
    );
  };

  return (
    <Card title="Information requested by the reviewer" testId="info-request-card">
      <div className="space-y-4">
        {req.question && (
          <Banner tone="warning" title="Reviewer question">
            {req.question}
          </Banner>
        )}
        {req.item_fields.length > 0 &&
          d.items.map((it, i) => (
            <fieldset key={it.id} className="rounded-lg border border-line/70 p-3">
              <legend className="px-1 text-sm font-semibold">
                Item {i + 1}: {it.food_description}
              </legend>
              <div className="grid gap-3 sm:grid-cols-2">
                {req.item_fields.map((f) => input(it.id, f))}
              </div>
            </fieldset>
          ))}
        {req.declaration_codes.map((c) => (
          <label key={c} className="flex items-start gap-3 text-sm">
            <input
              type="checkbox"
              className="mt-1 h-4 w-4"
              checked={codes.includes(c)}
              onChange={(e) =>
                setCodes((s) => (e.target.checked ? [...s, c] : s.filter((x) => x !== c)))
              }
              data-testid={`info-declaration-${c}-checkbox`}
            />
            <span>{declText(c)}</span>
          </label>
        ))}
        <TextAreaField
          label="Response note"
          rows={3}
          maxLength={2000}
          value={note}
          onChange={(e) => setNote(e.target.value)}
          data-testid="info-response-note-input"
        />
        {err && (
          <Banner tone="danger" title="Response not accepted" testId="info-request-error">
            {err.message} {Object.values(fe).join(' ')}{' '}
            <code className="font-mono text-xs">({err.code})</code>
          </Banner>
        )}
        <div className="flex justify-end">
          <Button
            loading={busy}
            onClick={() => void send()}
            data-testid="info-request-submit-button"
          >
            Send information and re-check
          </Button>
        </div>
      </div>
    </Card>
  );
}

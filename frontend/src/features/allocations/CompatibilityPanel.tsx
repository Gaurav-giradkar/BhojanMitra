import { useState } from 'react';
import { Badge } from '../../components/ui/Badge';
import { Button } from '../../components/ui/Button';
import { SelectField, TextField } from '../../components/ui/Field';
import { Card, EmptyState, ErrorState, Skeleton } from '../../components/ui/Surface';
import { useApiQuery } from '../../lib/useApi';
import { ErrorBanner, ReasonDialog } from './actions';
import { useAction } from './useAction';

interface Pair {
  id: string;
  donation_category_code: string;
  request_category_code: string;
  is_active: boolean;
  policy_reference: string;
}
interface Category {
  code: string;
  display_name: string;
}

const URL = '/admin/category-compatibility';

function PairRow({ p, onDone }: { p: Pair; onDone: () => void }) {
  const [open, setOpen] = useState(false);
  const act = useAction();
  const verb = p.is_active ? 'Deactivate' : 'Activate';
  return (
    <li
      className="flex flex-wrap items-center gap-2 px-5 py-3 text-sm"
      data-testid={`compat-pair-${p.id}`}
    >
      <p className="flex-1">
        <b>{p.donation_category_code}</b> donations may serve <b>{p.request_category_code}</b>{' '}
        requests · <span className="text-ink-soft">{p.policy_reference}</span>
      </p>
      <Badge
        tone={p.is_active ? 'success' : 'neutral'}
        label={p.is_active ? 'Active' : 'Inactive'}
      />
      <Button
        size="sm"
        variant="secondary"
        onClick={() => setOpen(true)}
        data-testid={`compat-toggle-${p.id}`}
      >
        {verb}
      </Button>
      <ReasonDialog
        open={open}
        title={`${verb} this compatibility pair?`}
        confirmLabel={verb}
        onClose={() => setOpen(false)}
        busy={act.busy}
        err={act.err}
        testId="compat-toggle-dialog"
        onConfirm={(reason) =>
          void act.run(
            `${URL}/${p.id}/state`,
            { body: { is_active: !p.is_active, reason } },
            () => {
              setOpen(false);
              onDone();
            },
          )
        }
      />
    </li>
  );
}

function CreatePair({ cats, onDone }: { cats: Category[]; onDone: () => void }) {
  const [from, setFrom] = useState('');
  const [to, setTo] = useState('');
  const [ref, setRef] = useState('');
  const act = useAction();
  const options = [
    <option key="" value="">
      Choose
    </option>,
    ...cats.map((c) => (
      <option key={c.code} value={c.code}>
        {c.display_name}
      </option>
    )),
  ];
  const body = {
    donation_category_code: from,
    request_category_code: to,
    policy_reference: ref.trim(),
  };
  return (
    <div
      className="mt-4 grid gap-3 border-t border-line pt-4 sm:grid-cols-3"
      data-testid="compat-create-form"
    >
      <SelectField
        label="Donated category"
        value={from}
        onChange={(e) => setFrom(e.target.value)}
        data-testid="compat-from"
      >
        {options}
      </SelectField>
      <SelectField
        label="May serve requests for"
        value={to}
        onChange={(e) => setTo(e.target.value)}
        data-testid="compat-to"
      >
        {options}
      </SelectField>
      <TextField
        label="Policy reference"
        value={ref}
        onChange={(e) => setRef(e.target.value)}
        data-testid="compat-reference"
      />
      <div className="sm:col-span-3">
        <ErrorBanner err={act.err} title="Pair not created" />
        <Button
          size="sm"
          disabled={!from || !to || from === to || ref.trim().length < 3 || act.busy}
          onClick={() =>
            void act.run(URL, { body }, () => (setFrom(''), setTo(''), setRef(''), onDone()))
          }
          data-testid="compat-create-submit"
        >
          Add pair
        </Button>
      </div>
    </div>
  );
}

export function CompatibilityPanel() {
  const q = useApiQuery<Pair[]>(URL);
  const cats = useApiQuery<Category[]>('/reference/food-categories');
  return (
    <Card title="Category compatibility (cross-category matches)" testId="admin-compatibility">
      {q.loading && !q.data && <Skeleton rows={2} />}
      {q.error && <ErrorState error={q.error} onRetry={q.reload} />}
      {q.data?.length === 0 && <EmptyState title="Only same-category matches are allowed" />}
      {!!q.data?.length && (
        <ul className="-mx-5 divide-y divide-line/70">
          {q.data.map((p) => (
            <PairRow key={p.id} p={p} onDone={q.reload} />
          ))}
        </ul>
      )}
      {cats.data && <CreatePair cats={cats.data} onDone={q.reload} />}
    </Card>
  );
}

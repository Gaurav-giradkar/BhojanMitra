import type { Tone } from '../../components/ui/labels';
import type {
  DonationDetail,
  DonationStatus,
  EligibilityResult,
  ItemField,
  NextAction,
  Quantity,
  RequestedInformation,
} from './types';

export const DONATION_STATUS: Record<DonationStatus, { label: string; tone: Tone }> = {
  DRAFT: { label: 'Draft', tone: 'neutral' },
  PENDING_ELIGIBILITY: { label: 'Awaiting eligibility check', tone: 'pending' },
  UNDER_REVIEW: { label: 'Under eligibility review', tone: 'warning' },
  AVAILABLE: { label: 'Available', tone: 'success' },
  PARTIALLY_ALLOCATED: { label: 'Partially allocated', tone: 'pending' },
  ALLOCATED: { label: 'Allocated', tone: 'pending' },
  PICKUP_IN_PROGRESS: { label: 'Pickup in progress', tone: 'pending' },
  PARTIALLY_COLLECTED: { label: 'Partially collected', tone: 'pending' },
  COLLECTED: { label: 'Collected', tone: 'pending' },
  DELIVERY_IN_PROGRESS: { label: 'Delivery in progress', tone: 'pending' },
  PARTIALLY_DELIVERED: { label: 'Partially delivered', tone: 'pending' },
  DELIVERED: { label: 'Delivered', tone: 'success' },
  CLOSED: { label: 'Closed', tone: 'neutral' },
  REJECTED: { label: 'Not eligible', tone: 'danger' },
  EXPIRED: { label: 'Expired', tone: 'neutral' },
  CANCELLED: { label: 'Cancelled', tone: 'neutral' },
  EXCEPTION: { label: 'Exception', tone: 'danger' },
};

export const ALL_STATUSES = Object.keys(DONATION_STATUS) as DonationStatus[];
export const CANCELLABLE: DonationStatus[] = [
  'DRAFT',
  'PENDING_ELIGIBILITY',
  'UNDER_REVIEW',
  'AVAILABLE',
];

export const RESULT: Record<EligibilityResult, { label: string; tone: Tone }> = {
  PENDING: { label: 'Pending', tone: 'pending' },
  PASS: { label: 'Passed', tone: 'success' },
  REVIEW_REQUIRED: { label: 'Needs review', tone: 'warning' },
  FAIL: { label: 'Failed', tone: 'danger' },
};

export const NEXT_ACTION: Record<NextAction, string> = {
  COMPLETE_AND_SUBMIT: 'Complete the draft and submit it for an eligibility check.',
  RUN_ELIGIBILITY: 'An eligibility policy is now published. Run the eligibility check.',
  AWAITING_POLICY:
    'Waiting for an administrator to publish an eligibility policy. The donation is not available until then.',
  PROVIDE_INFORMATION: 'A reviewer asked for more information. Respond below.',
  AWAITING_ADMIN_REVIEW: 'Waiting for an administrator to review eligibility.',
  AWAITING_MATCHING: 'Eligible and available. Matching with NGOs is not built yet.',
  NONE: '',
};

export const ITEM_FIELD_LABEL: Record<ItemField, string> = {
  prepared_at: 'Preparation time',
  declared_use_by_at: 'Use-by time',
  handling_notes: 'Handling instructions',
};

export function fmtDate(iso: string | null | undefined): string {
  if (!iso) return '—';
  return new Date(iso).toLocaleString('en-IN', { dateStyle: 'medium', timeStyle: 'short' });
}

export function qtyText(q: Quantity[]): string {
  return q.length ? q.map((x) => `${Number(x.quantity)} ${x.unit_code}`).join(' · ') : '—';
}

export const humanize = (code: string) =>
  code.charAt(0) + code.slice(1).toLowerCase().replace(/_/g, ' ');

/** The open reviewer request on the latest check, if the server says information is needed. */
export function openRequest(d: DonationDetail): RequestedInformation | null {
  const check = d.eligibility_checks[0];
  if (d.next_action !== 'PROVIDE_INFORMATION' || check?.review_status !== 'INFO_REQUESTED')
    return null;
  const review = [...check.reviews].reverse().find((r) => r.decision === 'REQUEST_INFORMATION');
  return (
    review?.requested_information ?? { item_fields: [], declaration_codes: [], question: null }
  );
}

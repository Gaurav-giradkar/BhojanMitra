import type { ReviewState } from '../../types/api';

export type Tone = 'neutral' | 'pending' | 'warning' | 'success' | 'danger';

export const REVIEW_STATE: Record<ReviewState, { label: string; tone: Tone }> = {
  PENDING_VERIFICATION: { label: 'Pending verification', tone: 'pending' },
  INFORMATION_REQUESTED: { label: 'More information requested', tone: 'warning' },
  INFORMATION_PROVIDED: { label: 'Information provided', tone: 'pending' },
  VERIFIED_ACTIVE: { label: 'Verified', tone: 'success' },
  VERIFIED_INACTIVE: { label: 'Verified · inactive', tone: 'neutral' },
  REJECTED: { label: 'Rejected', tone: 'danger' },
  SUSPENDED: { label: 'Suspended', tone: 'danger' },
};

export const ORG_TYPE_LABEL = { DONOR: 'Donor', RECIPIENT: 'NGO / Recipient' } as const;

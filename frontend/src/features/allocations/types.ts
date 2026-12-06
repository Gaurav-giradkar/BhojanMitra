import type { Quantity } from '../donations/types';

export interface OrgContact {
  id: string;
  display_name: string;
  legal_name: string;
  email: string | null;
  phone: string | null;
  address: Record<string, string | null>;
}

export interface CapacityWindow {
  id: string;
  starts_at: string;
  ends_at: string;
  unit_code: string;
  max_quantity: string;
  reserved_quantity: string;
  remaining_quantity: string;
  notes: string | null;
  status: 'ACTIVE' | 'CANCELLED';
}

export interface NgoRequest {
  id: string;
  recipient_organization_name: string | null;
  food_category_code: string;
  quantity_value: string;
  unit_code: string;
  required_by: string;
  notes: string | null;
  status: 'OPEN' | 'FULFILLED' | 'CANCELLED';
  status_reason: string | null;
  offered_or_accepted_quantity: string;
  accepted_quantity: string;
  received_shortfall_quantity: string;
  remaining_quantity: string;
  created_at: string;
}

export interface Candidate extends NgoRequest {
  recipient_city: string;
  distance_km: number | null;
  capacity_windows: CapacityWindow[];
  max_offer_quantity: string;
  same_category: boolean;
  donation_category_code: string;
}

export interface ItemAvailability {
  donation_item_id: string;
  position: number;
  food_category_code: string;
  food_description: string;
  unit_code: string;
  quantity_value: string;
  reserved_quantity: string;
  available_quantity: string;
  allocatable_quantity: string;
  declared_use_by_at: string | null;
}

export interface LegacyAllocation extends Allocation {
  task_status: string | null;
  receipt_lines: {
    receipt_item_id: string;
    donation_item_id: string;
    food_description: string;
    unit_code: string;
    presented_quantity: string | null;
    accepted_quantity: string | null;
    rejected_quantity: string | null;
    unaccounted_quantity: string | null;
  }[];
  bucket_items: ItemAvailability[];
}

export interface ReservedItem {
  donation_item_id: string;
  food_category_code: string;
  food_description: string;
  unit_code: string;
  quantity_value: string;
  declared_use_by_at: string | null;
}

export type ProvenanceStatus = 'VERIFIED' | 'LEGACY_UNRESOLVED';

export interface Allocation {
  id: string;
  status: 'OFFERED' | 'ACCEPTED' | 'REJECTED' | 'WITHDRAWN' | 'EXPIRED';
  quantity_value: string;
  food_category_code: string;
  expires_at: string | null;
  unit_code: string;
  donation: {
    id: string;
    reference: string;
    status: string;
    food_description: string | null;
    items: {
      food_category_code: string;
      food_description: string;
      quantity_value: string;
      unit_code: string;
      declared_use_by_at: string | null;
    }[];
    available_from: string;
    available_until: string;
    pickup_city: string | null;
  };
  capacity_window: CapacityWindow | null;
  donor_organization_name: string | null;
  recipient_organization_name: string | null;
  authorization_reason: string | null;
  decision_reason: string | null;
  decided_at: string | null;
  created_at: string;
  connection_id: string | null;
  coordination_status: CoordinationStatus | null;
  provenance_status: ProvenanceStatus;
  reservation_active: boolean;
  reserved_items: ReservedItem[];
  events: { event_type: string; actor_type: string; reason: string | null; created_at: string }[];
}

export type CoordinationStatus = 'CONTACTS_SHARED' | 'PICKUP_ARRANGED' | 'HANDED_OVER';

export interface Connection {
  id: string;
  coordination_status: CoordinationStatus;
  created_at: string;
  donor: OrgContact;
  recipient: OrgContact;
  pickup_address: Record<string, string | null>;
  donor_notes: string | null;
  allocation: Allocation;
}

export interface MatchableDonation {
  id: string;
  reference: string;
  status: string;
  food_description: string | null;
  item_count: number;
  quantities: Quantity[];
  remaining: Quantity[];
  available_from: string;
  available_until: string;
  donor_organization_name: string | null;
  pickup_city: string | null;
  eligibility_result: string | null;
  review_status: string | null;
  items: ItemAvailability[];
  legacy_unresolved_by_category: {
    food_category_code: string;
    unit_code: string;
    quantity: string;
  }[];
}

export interface Overview {
  organizations_pending_verification: number;
  eligibility_reviews_open: number;
  matchable_donations: number;
  open_ngo_requests: number;
  offers_pending_ngo_decision: number;
  offers_expired: number;
  offers_withdrawn: number;
  accepted_allocations: number;
  connections_by_status: Record<CoordinationStatus, number>;
}

export const COORDINATION: Record<CoordinationStatus, string> = {
  CONTACTS_SHARED: 'Contacts shared · arrange pickup',
  PICKUP_ARRANGED: 'Pickup arranged',
  HANDED_OVER: 'Food handed over',
};

export const ALLOC_TONE = {
  OFFERED: 'pending',
  ACCEPTED: 'success',
  REJECTED: 'danger',
  WITHDRAWN: 'neutral',
  EXPIRED: 'neutral',
} as const;
export const ALLOC_LABEL = {
  OFFERED: 'Awaiting NGO decision',
  ACCEPTED: 'Accepted',
  REJECTED: 'Rejected',
  WITHDRAWN: 'Withdrawn by admin',
  EXPIRED: 'Expired',
} as const;

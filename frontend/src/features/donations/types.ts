import type { OrgAddress } from '../../types/api';

export type DonationStatus =
  | 'DRAFT'
  | 'PENDING_ELIGIBILITY'
  | 'UNDER_REVIEW'
  | 'AVAILABLE'
  | 'PARTIALLY_ALLOCATED'
  | 'ALLOCATED'
  | 'PICKUP_IN_PROGRESS'
  | 'PARTIALLY_COLLECTED'
  | 'COLLECTED'
  | 'DELIVERY_IN_PROGRESS'
  | 'PARTIALLY_DELIVERED'
  | 'DELIVERED'
  | 'CLOSED'
  | 'REJECTED'
  | 'EXPIRED'
  | 'CANCELLED'
  | 'EXCEPTION';

export type EligibilityResult = 'PENDING' | 'PASS' | 'REVIEW_REQUIRED' | 'FAIL';
export type ItemField = 'prepared_at' | 'declared_use_by_at' | 'handling_notes';
export type NextAction =
  | 'COMPLETE_AND_SUBMIT'
  | 'RUN_ELIGIBILITY'
  | 'AWAITING_POLICY'
  | 'PROVIDE_INFORMATION'
  | 'AWAITING_ADMIN_REVIEW'
  | 'AWAITING_MATCHING'
  | 'NONE';

export interface Quantity {
  unit_code: string;
  quantity: string;
}

export interface DonationRow {
  id: string;
  reference: string;
  status: DonationStatus;
  food_category_code: string | null;
  food_description: string | null;
  item_count: number;
  quantities: Quantity[];
  available_from: string;
  available_until: string;
  eligibility_result: EligibilityResult | null;
  review_status: string | null;
  policy_version: string | null;
  next_action: NextAction;
  created_at: string;
  submitted_at: string | null;
}

export interface DonationItem {
  id: string;
  food_category_code: string;
  food_description: string;
  quantity_value: string;
  unit_code: string;
  prepared_at: string | null;
  declared_use_by_at: string | null;
  handling_notes: string | null;
}

export interface RuleResult {
  rule_code: string;
  result: Exclude<EligibilityResult, 'PENDING'>;
  reason_code: string;
  safe_message: string;
  item_index: number | null;
}

export interface RequestedInformation {
  item_fields: ItemField[];
  declaration_codes: string[];
  question: string | null;
}

export interface EligibilityCheck {
  id: string;
  policy_version: string;
  overall_result: EligibilityResult;
  review_status: string;
  review_reason: string | null;
  reviewed_at: string | null;
  created_at: string;
  rule_results: RuleResult[];
  reviews: {
    decision: 'APPROVE' | 'REJECT' | 'REQUEST_INFORMATION';
    reason: string;
    requested_information: RequestedInformation | null;
    created_at: string;
  }[];
}

export interface TimelineEvent {
  event_type: string;
  from_status: DonationStatus | null;
  to_status: DonationStatus | null;
  actor_type: string;
  actor_display_name: string | null;
  reason: string | null;
  created_at: string;
}

export interface DonationMedia {
  id: string;
  media_type: string;
  file_size_bytes: number;
  original_filename: string | null;
  content_url: string;
  created_at: string;
}

export interface DonationDetail extends DonationRow {
  donor_organization_id: string;
  donor_organization_name: string | null;
  pickup_address: OrgAddress;
  pickup_location: { latitude: number; longitude: number } | null;
  donor_notes: string | null;
  declaration_codes: string[];
  items: DonationItem[];
  eligibility_checks: EligibilityCheck[];
  timeline: TimelineEvent[];
  media: DonationMedia[];
}

export interface DonorSummary {
  total_donations: number;
  status_counts: Partial<Record<DonationStatus, number>>;
  active_donations: number;
  under_eligibility_review: number;
  available_quantity: Quantity[];
  allocated_quantity: Quantity[];
  pickups_and_deliveries_in_progress: number;
  completed_with_verified_receipt: number;
  drafts: number;
  policy_published: boolean;
}

export interface FoodCategory {
  code: string;
  display_name: string;
  description: string | null;
  is_active: boolean;
}

export interface MeasurementUnit {
  code: string;
  display_name: string;
  dimension: string;
  decimal_places: number;
  is_active: boolean;
}

export interface ActivePolicy {
  id: string;
  version: string;
  status: string;
  published_at: string | null;
  declarations: { code: string; text: string; category_codes: string[] }[];
  required_item_fields: { field: ItemField; category_codes: string[] }[];
}

export interface ApiMeta {
  request_id: string;
  page?: number;
  page_size?: number;
  total?: number;
  unread?: number;
}

export interface ApiEnvelope<T> {
  data: T;
  meta: ApiMeta;
}

export interface ApiErrorDetail {
  field?: string;
  reason: string;
}

export interface ApiErrorBody {
  error: { code: string; message: string; details: ApiErrorDetail[] };
  meta: ApiMeta;
}

export type CheckStatus = 'ok' | 'error' | 'not_configured' | 'unknown';

export interface DependencyCheck {
  status: CheckStatus;
  detail?: string;
  version?: string;
  revision?: string;
  project_id?: string;
}

export interface HealthData {
  status: 'ok';
  service: string;
  version: string;
}

export interface ReadyData {
  status: 'ready' | 'not_ready';
  environment: string;
  checks: Record<string, DependencyCheck>;
}

export interface MeMembership {
  id: string;
  organization_id: string;
  organization_type: 'DONOR' | 'RECIPIENT';
  organization_display_name: string;
  verification_status: string;
  operational_status: string;
  review_state?: ReviewState | null;
  membership_role: string;
  status: string;
}

export type Capability = 'donor' | 'ngo' | 'volunteer' | 'admin';

export interface MeData {
  user: {
    id: string;
    email: string | null;
    display_name: string;
    phone: string | null;
    status: string;
    last_login_at: string | null;
    created_at: string;
  };
  memberships: MeMembership[];
  volunteer_profile: {
    id: string;
    verification_status: string;
    availability_status: string;
  } | null;
  is_platform_admin: boolean;
  capabilities: Record<Capability, boolean>;
}

export type ReviewState =
  | 'PENDING_VERIFICATION'
  | 'INFORMATION_REQUESTED'
  | 'INFORMATION_PROVIDED'
  | 'VERIFIED_ACTIVE'
  | 'VERIFIED_INACTIVE'
  | 'REJECTED'
  | 'SUSPENDED';

export type OrgType = 'DONOR' | 'RECIPIENT';
export type Decision = 'APPROVE' | 'REJECT' | 'REQUEST_INFORMATION' | 'SUSPEND' | 'REINSTATE';

export interface OrgAddress {
  line1: string;
  line2: string | null;
  locality: string | null;
  city: string;
  region: string;
  postal_code: string | null;
  country_code: string;
}

export interface Organization {
  id: string;
  organization_type: OrgType;
  legal_name: string;
  display_name: string;
  registration_reference: string | null;
  email: string | null;
  phone: string | null;
  address: OrgAddress;
  location: { latitude: number; longitude: number } | null;
  verification_status: string;
  operational_status: string;
  review_state: ReviewState;
  latest_decision: { decision: Decision; reason: string | null; created_at: string } | null;
  created_at: string;
  updated_at: string;
  my_membership_role?: string | null;
  verification_history?: VerificationEvent[];
}

export interface VerificationEvent {
  id: string;
  decision: Decision;
  reason: string | null;
  reference_ids: string[];
  actor_display_name: string;
  created_at: string;
}

export interface Member {
  id: string;
  user_id: string;
  display_name: string;
  email: string | null;
  membership_role: string;
  status: string;
}

export interface AppNotification {
  id: string;
  notification_type: string;
  title: string;
  message: string;
  resource_type: string | null;
  resource_id: string | null;
  read_at: string | null;
  created_at: string;
}

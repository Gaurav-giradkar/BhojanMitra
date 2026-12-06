export interface VolunteerProfile {
  id: string;
  display_name: string | null;
  verification_status: string;
  availability_status: string;
  service_area: string | null;
  vehicle_type: string | null;
  vehicle_capacity: string | null;
  availability_notes: string | null;
  emergency_contact: string | null;
}

export interface Party {
  display_name: string;
  phone: string | null;
  address: string;
}

export interface Task {
  id: string;
  status: string;
  allocation_id: string;
  quantity_value: string;
  unit_code: string;
  food_category_code: string;
  donation_reference: string;
  available_from: string;
  available_until: string;
  pickup_address: string;
  pickup_notes: string | null;
  donor: Party;
  recipient: Party;
  volunteer: { id: string; display_name: string | null } | null;
  provenance_status: 'VERIFIED' | 'LEGACY_UNRESOLVED';
  items: {
    donation_item_id: string;
    reservation_id: string;
    food_description: string;
    quantity_value: string;
    reserved_quantity: string;
    unit_code: string;
    declared_use_by_at: string | null;
    receipt: Record<
      'presented_quantity' | 'accepted_quantity' | 'rejected_quantity' | 'unaccounted_quantity',
      string | null
    > | null;
  }[];
  timeline: {
    event_type: string;
    to_status: string | null;
    actor_type: string;
    note: string | null;
    created_at: string;
  }[];
}

export interface Lot {
  id: string;
  food_category_code: string;
  food_description: string;
  unit_code: string;
  expires_at: string | null;
  status: string;
  expired: boolean;
  received_quantity: string;
  distributed_quantity: string;
  balance: string;
  reserved: string;
  available: string;
  distributable: boolean;
}

export interface DistributionRec {
  id: string;
  title: string;
  status: 'RESERVED' | 'CONFIRMED' | 'CANCELLED';
  beneficiary_count: number;
  created_at: string;
  items: {
    lot_id: string;
    food_description: string;
    unit_code: string;
    quantity: string;
    lot_status: string;
    blocked_reason: string | null;
  }[];
}

export interface IncidentRec {
  id: string;
  incident_type: string;
  severity: string;
  status: string;
  description: string;
  lot_id: string | null;
  resolution: string | null;
  created_at: string;
}

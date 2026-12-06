import { HandHeart, Building2, Bike, ShieldCheck, type LucideIcon } from 'lucide-react';

export interface Workspace {
  id: 'donor' | 'ngo' | 'volunteer' | 'admin';
  label: string;
  path: string;
  icon: LucideIcon;
  summary: string;
  orgType?: 'DONOR' | 'RECIPIENT';
  modules: string[];
}

export const workspaceForOrgType = (t: 'DONOR' | 'RECIPIENT') =>
  WORKSPACES.find((w) => w.orgType === t)!;

// Workspace areas from UI_UX_SPECIFICATION.md §3. Screens are built in later milestones.
export const WORKSPACES: Workspace[] = [
  {
    id: 'donor',
    label: 'Donor',
    path: '/donor',
    icon: HandHeart,
    summary: 'Register surplus food, follow eligibility and track pickup and delivery.',
    orgType: 'DONOR',
    modules: [
      'Donation registration',
      'Food eligibility checks',
      'Donation status and allocation progress',
      'Pickup and delivery tracking',
    ],
  },
  {
    id: 'ngo',
    label: 'NGO',
    path: '/ngo',
    icon: Building2,
    summary: 'Manage demand, inventory, receiving capacity, offers, receipts and distribution.',
    orgType: 'RECIPIENT',
    modules: [
      'Demand management',
      'Inventory and inventory ledger',
      'Receiving-capacity windows',
      'Incoming allocation offers',
      'OTP receipt verification',
      'Distribution records',
    ],
  },
  {
    id: 'volunteer',
    label: 'Volunteer',
    path: '/volunteer',
    icon: Bike,
    summary: 'Accept assigned tasks, record pickups, deliveries and handover attempts.',
    modules: ['Volunteer onboarding', 'Assigned tasks', 'Pickup and delivery attempts'],
  },
  {
    id: 'admin',
    label: 'Admin',
    path: '/admin',
    icon: ShieldCheck,
    summary:
      'Verify organisations, review eligibility, dispatch volunteers and resolve exceptions.',
    modules: [],
  },
];

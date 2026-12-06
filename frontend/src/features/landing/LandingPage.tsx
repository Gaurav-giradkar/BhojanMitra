import { signInWithCustomToken, signOut } from 'firebase/auth';
import { ArrowRight, Building2, HandHeart, ShieldCheck, Truck } from 'lucide-react';
import { useState } from 'react';
import { Link, useNavigate } from 'react-router-dom';
import { Button } from '../../components/ui/Button';
import { Banner } from '../../components/ui/Surface';
import { ApiError, apiRequest } from '../../lib/apiClient';
import { getFirebaseAuth, isFirebaseConfigured } from '../../lib/firebase';

const STEPS = [
  'Donation',
  'Eligibility',
  'Matching',
  'Allocation',
  'NGO acceptance',
  'Volunteer pickup',
  'Delivery',
  'OTP receipt',
  'Inventory',
  'Distribution',
];
const ROLES = [
  {
    role: 'DONOR',
    to: '/donor',
    icon: Building2,
    title: 'Explore as Donor',
    text: 'A fictional caterer, restaurant or event venue registering surplus food.',
  },
  {
    role: 'NGO',
    to: '/ngo',
    icon: HandHeart,
    title: 'Explore as NGO',
    text: 'A fictional NGO with a food requirement, receiving window, receipts, inventory and distribution.',
  },
  {
    role: 'VOLUNTEER',
    to: '/volunteer',
    icon: Truck,
    title: 'Explore as Volunteer',
    text: 'A verified fictional volunteer who accepts pickups and verifies handover by OTP.',
  },
] as const;

export const isDemoSession = () =>
  isFirebaseConfigured && (getFirebaseAuth().currentUser?.uid.startsWith('demo-') ?? false);

export function DemoBanner() {
  const navigate = useNavigate();
  if (!isDemoSession()) return null;
  const leave = async () => {
    await signOut(getFirebaseAuth());
    navigate('/');
  };
  return (
    <div
      className="mb-4 flex flex-wrap items-center gap-3 rounded-lg border-2 border-dashed border-chili bg-chili/10 px-4 py-2 text-sm font-bold uppercase tracking-wider text-chili"
      data-testid="demo-banner"
    >
      <span className="flex-1">Demo mode — fictional data, isolated from real organizations</span>
      <button
        type="button"
        className="underline"
        onClick={() => void leave()}
        data-testid="demo-reset-button"
      >
        Start a fresh demo
      </button>
      <button
        type="button"
        className="underline"
        onClick={() => void leave()}
        data-testid="demo-home-button"
      >
        Return to home
      </button>
    </div>
  );
}

export function LandingPage() {
  const navigate = useNavigate();
  const [busy, setBusy] = useState<string | null>(null);
  const [err, setErr] = useState<string | null>(null);
  const start = async (role: string, to: string) => {
    // Re-entering the same role keeps the visitor's existing fictional workspace instead of creating another.
    const uid = isFirebaseConfigured ? getFirebaseAuth().currentUser?.uid : undefined;
    if (uid?.startsWith(`demo-${role.toLowerCase()}-`)) {
      navigate(to);
      return;
    }
    setBusy(role);
    setErr(null);
    try {
      if (uid?.startsWith('demo-')) await signOut(getFirebaseAuth());
      const res = await apiRequest<{ custom_token: string }>('/demo/session', {
        method: 'POST',
        body: { role },
      });
      await signInWithCustomToken(getFirebaseAuth(), res.data.custom_token);
      navigate(to);
    } catch (x) {
      setErr(
        x instanceof ApiError
          ? `${x.message} (${x.code})`
          : 'Demo sign-in failed. Check your connection and try again.',
      );
    } finally {
      setBusy(null);
    }
  };
  return (
    <div className="min-h-screen bg-paper px-6 py-12 sm:px-12" data-testid="landing-page">
      <div className="mx-auto max-w-5xl space-y-12">
        <header className="space-y-5">
          <p className="font-mono text-xs uppercase tracking-[0.25em] text-ink-soft">
            BhojanMitra · food rescue network
          </p>
          <h1 className="max-w-3xl font-display text-4xl font-bold leading-tight sm:text-6xl">
            Surplus food from weddings, restaurants and caterers — to people who need it, with every
            step on record.
          </h1>
          <p className="max-w-2xl text-lg text-ink-soft">
            Donors register food, a versioned safety policy checks it, administrators match it to
            verified NGOs within their receiving capacity, volunteers deliver it and the NGO
            confirms receipt with a one-time code before it becomes inventory.
          </p>
          <div className="flex flex-wrap gap-3">
            <Link to="/sign-in">
              <Button icon={<ArrowRight size={16} />} data-testid="landing-signin-button">
                Sign in or continue with Google
              </Button>
            </Link>
          </div>
        </header>
        <ol className="flex flex-wrap gap-2 text-sm" data-testid="landing-lifecycle">
          {STEPS.map((s, i) => (
            <li key={s} className="rounded-full border border-line bg-card px-3 py-1">
              <span className="font-mono text-ink-soft">{i + 1}</span> {s}
            </li>
          ))}
        </ol>
        <section className="space-y-4" data-testid="landing-demo">
          <h2 className="font-display text-2xl font-semibold">
            Explore the demo — no registration
          </h2>
          <p className="text-sm text-ink-soft">
            Each click creates a private, fictional workspace just for you. Demo organizations are
            isolated from real records and can never be matched with them.
          </p>
          {err && <Banner tone="danger" title={err} testId="demo-error" />}
          {busy && (
            <p className="text-sm font-semibold" role="status" data-testid="demo-preparing">
              Preparing your fictional {busy.toLowerCase()} workspace — creating organizations, food
              and offers with the real workflow…
            </p>
          )}
          <div className="grid gap-4 md:grid-cols-2 lg:grid-cols-4">
            {ROLES.map((r) => (
              <div key={r.role} className="flex flex-col rounded-xl border border-line bg-card p-5">
                <r.icon size={22} aria-hidden />
                <h3 className="mt-3 font-semibold">{r.title}</h3>
                <p className="mt-1 flex-1 text-sm text-ink-soft">{r.text}</p>
                <Button
                  className="mt-4"
                  loading={busy === r.role}
                  disabled={!!busy}
                  onClick={() => void start(r.role, r.to)}
                  data-testid={`demo-${r.role.toLowerCase()}-button`}
                >
                  Start
                </Button>
              </div>
            ))}
            <div
              className="flex flex-col rounded-xl border border-dashed border-line p-5"
              data-testid="demo-admin-card"
            >
              <ShieldCheck size={22} aria-hidden />
              <h3 className="mt-3 font-semibold">Admin demo</h3>
              <p className="mt-1 flex-1 text-sm text-ink-soft">
                Not public: administrator tools see all records, so a safely restricted admin demo
                isn't available yet. Ask the team for a guided walkthrough.
              </p>
            </div>
          </div>
        </section>
      </div>
    </div>
  );
}

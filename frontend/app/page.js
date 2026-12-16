"use client";
import { useEffect } from "react";
import { useRouter } from "next/navigation";
import Link from "next/link";
import PulseSignature from "@/components/PulseSignature";
import { isAuthenticated } from "@/lib/api";

const stages = [
  {
    label: "Cold",
    color: "text-slate-450",
    desc: "A fresh or dormant mailbox. Gmail has no trust signal yet — first sends are a coin flip between inbox and spam.",
  },
  {
    label: "Warming",
    color: "text-ember-500",
    desc: "Real conversations, real replies, gradual volume. The signal a genuine, engaged sender produces.",
  },
  {
    label: "Warm",
    color: "text-mint-500",
    desc: "Consistent inbox placement, a health score that holds under load, ready for real outreach volume.",
  },
];

const features = [
  {
    title: "Real Gmail-to-Gmail conversations",
    desc: "Authorized mailboxes exchange unique, human-timed threads — opened, replied to, archived. Not a ping between two black boxes.",
  },
  {
    title: "Spam rescue, automatically",
    desc: "Every inbound message is checked for spam placement and pulled back into the inbox, then marked read, starred, and important.",
  },
  {
    title: "Health-gated ramp-up",
    desc: "Daily volume climbs on a real curve — but freezes or throttles back the moment deliverability actually suffers, instead of blindly scaling.",
  },
  {
    title: "1,000+ template corpus, zero AI calls",
    desc: "A combinatorial engine mixes phrasing, tone, and structure for near-infinite unique emails, filtered against spam-trigger language before send.",
  },
  {
    title: "SPF / DKIM / DMARC, checked for real",
    desc: "Actual DNS lookups against your sending domain, not a heuristic — the single biggest lever on inbox placement.",
  },
  {
    title: "Built for agencies",
    desc: "Group mailboxes into client workspaces, monitor dozens of accounts at once, get webhooks the moment something needs attention.",
  },
];

export default function LandingPage() {
  const router = useRouter();

  useEffect(() => {
    if (isAuthenticated()) router.replace("/dashboard");
  }, [router]);

  return (
    <div className="min-h-screen">
      <nav className="max-w-6xl mx-auto px-4 sm:px-6 py-6 flex items-center justify-between">
        <span className="font-display font-semibold text-lg tracking-tight text-ink">WarmUp</span>
        <div className="hidden sm:flex items-center gap-8 text-sm font-medium text-slate-450">
          <Link href="/#how-it-works" className="hover:text-ink transition-colors">How it works</Link>
          <Link href="/pricing" className="hover:text-ink transition-colors">Pricing</Link>
        </div>
        <div className="flex items-center gap-3">
          <Link href="/login" className="btn-ghost text-sm">Log in</Link>
          <Link href="/register" className="btn-primary text-sm px-4 py-2">Get started</Link>
        </div>
      </nav>

      <header className="bg-ink text-white rounded-b-[2.5rem] overflow-hidden relative">
        <div className="max-w-6xl mx-auto px-4 sm:px-6 pt-16 pb-24 relative z-10">
          <p className="eyebrow text-ember-400 mb-5">Email deliverability infrastructure</p>
          <h1 className="font-display font-semibold text-[2.75rem] sm:text-6xl leading-[1.04] tracking-tight max-w-2xl">
            Every mailbox starts cold.
            <br />
            <span className="text-white/50">We make it warm.</span>
          </h1>
          <p className="mt-6 max-w-lg text-white/65 text-lg leading-relaxed">
            Connect Gmail, and let real conversations rebuild sender trust —
            monitored, health-gated, and automatic. No blind volume ramps,
            no guessing why you're landing in spam.
          </p>
          <div className="mt-8 flex flex-wrap items-center gap-4">
            <Link href="/register" className="btn-primary px-6 py-3">
              Start warming up →
            </Link>
            <Link href="/pricing" className="text-sm font-medium text-white/70 hover:text-white transition-colors">
              See pricing
            </Link>
          </div>
          <p className="mt-5 font-mono text-xs text-white/40">Starts at $39/mo · 10 mailboxes included</p>
        </div>

        <div className="relative z-10 px-4 sm:px-6 pb-4">
          <div className="max-w-6xl mx-auto">
            <PulseSignature className="w-full h-32 sm:h-40" />
            <div className="max-w-6xl mx-auto flex justify-between font-mono text-[11px] uppercase tracking-wider text-white/35 -mt-2 pb-10">
              <span>Cold</span>
              <span>Warming</span>
              <span className="text-mint-500">Warm &amp; trusted</span>
            </div>
          </div>
        </div>
      </header>

      <section id="how-it-works" className="max-w-6xl mx-auto px-4 sm:px-6 py-20">
        <p className="eyebrow text-ember-500 mb-3">The arc of a mailbox</p>
        <h2 className="font-display font-semibold text-3xl sm:text-4xl mb-12 max-w-xl">
          Trust isn't switched on. It's built.
        </h2>
        <div className="grid sm:grid-cols-3 gap-px bg-ink/[0.06] rounded-2xl overflow-hidden border border-ink/[0.06]">
          {stages.map((s, i) => (
            <div key={s.label} className="bg-white p-8">
              <span className="font-mono text-xs text-slate-450">0{i + 1}</span>
              <h3 className={`font-display font-semibold text-2xl mt-3 mb-2 ${s.color}`}>{s.label}</h3>
              <p className="text-sm text-slate-450 leading-relaxed">{s.desc}</p>
            </div>
          ))}
        </div>
      </section>

      <section className="bg-white border-y border-ink/[0.06]">
        <div className="max-w-6xl mx-auto px-4 sm:px-6 py-20">
          <p className="eyebrow text-ember-500 mb-3">What's inside</p>
          <h2 className="font-display font-semibold text-3xl sm:text-4xl mb-12 max-w-xl">
            Everything warm-up needs, nothing it doesn't.
          </h2>
          <div className="grid sm:grid-cols-2 lg:grid-cols-3 gap-6">
            {features.map((f) => (
              <div key={f.title} className="card">
                <h3 className="font-display font-semibold text-base mb-2">{f.title}</h3>
                <p className="text-sm text-slate-450 leading-relaxed">{f.desc}</p>
              </div>
            ))}
          </div>
        </div>
      </section>

      <section className="max-w-6xl mx-auto px-4 sm:px-6 py-20 text-center">
        <h2 className="font-display font-semibold text-3xl sm:text-4xl mb-6">
          Ready to warm up your first mailbox?
        </h2>
        <Link href="/register" className="btn-primary inline-block px-8 py-3.5">
          Get started — free to set up
        </Link>
      </section>

      <footer className="max-w-6xl mx-auto px-4 sm:px-6 py-8 border-t border-ink/[0.06] flex flex-col sm:flex-row items-center justify-between gap-4 text-sm text-slate-450">
        <span className="font-mono text-xs">© {new Date().getFullYear()} WarmUp</span>
        <div className="flex gap-6">
          <Link href="/privacy" className="hover:text-ink transition-colors">Privacy</Link>
          <Link href="/terms" className="hover:text-ink transition-colors">Terms</Link>
          <Link href="/pricing" className="hover:text-ink transition-colors">Pricing</Link>
        </div>
      </footer>
    </div>
  );
}

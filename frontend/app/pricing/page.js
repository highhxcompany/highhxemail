"use client";
import { useEffect, useState } from "react";
import Link from "next/link";
import { useRouter } from "next/navigation";
import { api, isAuthenticated } from "@/lib/api";
import { useToast } from "@/components/Toast";

const intervals = [
  { key: "monthly", label: "Monthly", multiplier: 1 },
  { key: "quarterly", label: "Quarterly", multiplier: 2.85 },
  { key: "yearly", label: "Yearly", multiplier: 10 },
];

export default function PricingPage() {
  const router = useRouter();
  const toast = useToast();
  const [plans, setPlans] = useState([]);
  const [interval, setInterval_] = useState("monthly");
  const [loadingTier, setLoadingTier] = useState(null);
  const authed = typeof window !== "undefined" && isAuthenticated();

  useEffect(() => {
    api
      .get("/billing/plans")
      .then(({ data }) => setPlans(data))
      .catch((err) => toast.error(err.response?.data?.detail || "Failed to load plans"));
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, []);

  const activeInterval = intervals.find((i) => i.key === interval);

  async function handleBuyNow(plan) {
    if (!authed) {
      router.push("/register");
      return;
    }
    setLoadingTier(plan.tier);
    try {
      const { data } = await api.post("/billing/checkout", { tier: plan.tier, billing_interval: interval });
      window.location.href = data.checkout_url;
    } catch (err) {
      const detail = err.response?.data?.detail || "Checkout is unavailable right now";
      toast.error(detail);
    } finally {
      setLoadingTier(null);
    }
  }

  return (
    <div className="min-h-screen">
      <nav className="max-w-6xl mx-auto px-4 sm:px-6 py-6 flex items-center justify-between">
        <Link href="/" className="font-display font-semibold text-lg text-ink">WarmUp</Link>
        <div className="flex items-center gap-3">
          <Link href="/login" className="btn-ghost text-sm">Log in</Link>
          <Link href="/register" className="btn-primary text-sm px-4 py-2">Get started</Link>
        </div>
      </nav>

      <main className="max-w-6xl mx-auto px-4 sm:px-6 pb-24 pt-6">
        <div className="text-center max-w-2xl mx-auto mb-10">
          <p className="eyebrow text-ember-500 mb-3">Pricing</p>
          <h1 className="font-display font-semibold text-4xl sm:text-5xl tracking-tight">
            Pay for mailboxes, not features
          </h1>
          <p className="text-slate-450 mt-4 leading-relaxed">
            Every plan includes the full warm-up engine, spam rescue, and deliverability
            checks — pick the tier that matches how many mailboxes you run.
          </p>
        </div>

        <div className="flex justify-center mb-12">
          <div className="bg-white border border-ink/10 rounded-full p-1 inline-flex">
            {intervals.map((i) => (
              <button
                key={i.key}
                onClick={() => setInterval_(i.key)}
                className={`px-4 py-1.5 rounded-full text-sm font-medium transition-colors ${
                  interval === i.key ? "bg-ink text-white" : "text-slate-450 hover:text-ink"
                }`}
              >
                {i.label}
                {i.key === "yearly" && <span className="ml-1.5 text-mint-500 font-mono text-xs">-17%</span>}
              </button>
            ))}
          </div>
        </div>

        <div className="grid md:grid-cols-3 gap-6">
          {plans.map((plan) => {
            const isPopular = plan.tier === "growth";
            const price = (plan.monthly_price_usd * activeInterval.multiplier).toFixed(0);
            return (
              <div
                key={plan.id}
                className={`rounded-2xl p-8 relative ${
                  isPopular
                    ? "bg-ink text-white shadow-2xl shadow-ink/20 md:-translate-y-3"
                    : "bg-white border border-ink/[0.08]"
                }`}
              >
                {isPopular && (
                  <span className="absolute -top-3 left-8 pill bg-ember-500 text-white font-mono tracking-wide">
                    MOST WARMED
                  </span>
                )}
                <h2 className="font-display font-semibold text-xl mb-1">{plan.name}</h2>
                <p className={`text-sm mb-6 ${isPopular ? "text-white/60" : "text-slate-450"}`}>{plan.tagline}</p>

                <p className="mb-1 flex items-baseline gap-1">
                  <span className="font-display font-semibold text-4xl">${price}</span>
                  <span className={`font-mono text-sm ${isPopular ? "text-white/50" : "text-slate-450"}`}>
                    /{activeInterval.label.toLowerCase()}
                  </span>
                </p>

                <button
                  onClick={() => handleBuyNow(plan)}
                  disabled={loadingTier === plan.tier}
                  className={`w-full mt-6 mb-7 font-semibold px-4 py-3 rounded-xl transition-colors disabled:opacity-60 ${
                    isPopular ? "bg-ember-500 hover:bg-ember-600 text-white" : "bg-ink hover:bg-ink-soft text-white"
                  }`}
                >
                  {loadingTier === plan.tier ? "Redirecting to checkout…" : "Subscribe"}
                </button>

                <ul className={`space-y-3 text-sm ${isPopular ? "text-white/80" : "text-slate-450"}`}>
                  <li className="flex gap-2">
                    <span className={isPopular ? "text-mint-400" : "text-mint-500"}>✓</span>
                    {plan.included_mailboxes} mailboxes included
                  </li>
                  <li className="flex gap-2">
                    <span className={isPopular ? "text-mint-400" : "text-mint-500"}>✓</span>
                    ${Number(plan.extra_mailbox_price_usd).toFixed(2)}/extra mailbox
                  </li>
                  <li className="flex gap-2">
                    <span className={isPopular ? "text-mint-400" : "text-mint-500"}>✓</span>
                    {plan.deliverability_test_credits} deliverability checks/mo
                  </li>
                  <li className="flex gap-2">
                    <span className={isPopular ? "text-mint-400" : "text-mint-500"}>✓</span>
                    {plan.priority_support ? "Priority support" : "Standard support"}
                  </li>
                  {plan.api_access && (
                    <li className="flex gap-2">
                      <span className={isPopular ? "text-mint-400" : "text-mint-500"}>✓</span>
                      API + webhook access
                    </li>
                  )}
                </ul>
              </div>
            );
          })}
        </div>

        {plans.length === 0 && (
          <div className="grid md:grid-cols-3 gap-6">
            {[0, 1, 2].map((i) => (
              <div key={i} className="card animate-pulse">
                <div className="h-5 w-24 bg-ink/10 rounded mb-3" />
                <div className="h-4 w-40 bg-ink/10 rounded mb-8" />
                <div className="h-9 w-28 bg-ink/10 rounded mb-8" />
                <div className="h-11 w-full bg-ink/10 rounded-xl" />
              </div>
            ))}
          </div>
        )}

        <p className="text-center text-slate-450 text-sm mt-14 font-mono">
          Secure checkout powered by Lemon Squeezy · upgrade, downgrade, or cancel anytime
        </p>
      </main>
    </div>
  );
}
